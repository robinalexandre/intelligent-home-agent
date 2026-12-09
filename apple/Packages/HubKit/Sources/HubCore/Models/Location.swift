import Foundation

/// Where a zone comes from: home, a wing spot and `LOCATION_ZONES` are the hub's
/// configuration; `app` places were added in Lineup and are the only ones it changes.
public enum LocationZoneSource: String, LenientEnum, CaseIterable {
    case home, spot, config, app, unknown

    public static let unknownValue = LocationZoneSource.unknown
}

/// A place the iPhone watches (`GET /location/zones`, docs/hub-api.md §15): home, a wing
/// spot or a named place. Entering or leaving it is told to the hub.
public struct LocationZone: Codable, Hashable, Identifiable, Sendable {
    public var id: String
    public var name: String
    public var latitude: Double
    public var longitude: Double
    public var radiusM: Double
    public var home: Bool
    public var source: LocationZoneSource
    /// Only the places added in the app are changed or deleted there.
    public var editable: Bool

    public init(
        id: String, name: String, latitude: Double, longitude: Double, radiusM: Double, home: Bool,
        source: LocationZoneSource = .config, editable: Bool = false
    ) {
        self.id = id
        self.name = name
        self.latitude = latitude
        self.longitude = longitude
        self.radiusM = radiusM
        self.home = home
        self.source = source
        self.editable = editable
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(String.self, forKey: .id)
        name = try container.decode(String.self, forKey: .name)
        latitude = try container.decode(Double.self, forKey: .latitude)
        longitude = try container.decode(Double.self, forKey: .longitude)
        radiusM = try container.decode(Double.self, forKey: .radiusM)
        home = try container.decode(Bool.self, forKey: .home)
        source = try container.decodeIfPresent(LocationZoneSource.self, forKey: .source) ?? (home ? .home : .config)
        editable = try container.decodeIfPresent(Bool.self, forKey: .editable) ?? false
    }

    enum CodingKeys: String, CodingKey {
        case id, name, latitude, longitude, home, source, editable
        case radiusM = "radius_m"
    }
}

/// `POST /location/zones`, `PUT /location/zones/{id}`: a place of the app's own.
public struct LocationPlaceForm: Codable, Hashable, Sendable {
    public var name: String
    public var latitude: Double
    public var longitude: Double
    public var radiusM: Double

    public init(name: String, latitude: Double, longitude: Double, radiusM: Double) {
        self.name = name
        self.latitude = latitude
        self.longitude = longitude
        self.radiusM = radiusM
    }

    enum CodingKeys: String, CodingKey {
        case name, latitude, longitude
        case radiusM = "radius_m"
    }
}

public struct LocationZoneResponse: Codable, Hashable, Sendable {
    public var zone: LocationZone

    public init(zone: LocationZone) { self.zone = zone }
}

/// A task the assistant runs when the iPhone enters or leaves a place (`GET /location/tasks`).
public struct ZoneTask: Codable, Hashable, Identifiable, Sendable {
    public var id: String
    public var rev: String?
    /// The first place's id; nil when no place has the task's first place name any more.
    public var zone: String?
    public var zoneName: String
    /// Every place of the task that still exists; nil from a hub that knows one place only.
    public var zones: [String]?
    public var zoneNames: [String]?
    public var kind: ZoneTransitionKind
    public var title: String
    public var request: String
    public var until: String?
    /// Off, the task stays but no crossing starts it; nil from an older hub (on).
    public var enabled: Bool?
    /// The hub's own departure check: it can be turned off, not changed.
    public var builtin: Bool?

    public init(
        id: String, rev: String? = nil, zone: String?, zoneName: String, zones: [String]? = nil,
        zoneNames: [String]? = nil, kind: ZoneTransitionKind, title: String, request: String,
        until: String? = nil, enabled: Bool? = nil, builtin: Bool? = nil
    ) {
        self.id = id
        self.rev = rev
        self.zone = zone
        self.zoneName = zoneName
        self.zones = zones
        self.zoneNames = zoneNames
        self.kind = kind
        self.title = title
        self.request = request
        self.until = until
        self.enabled = enabled
        self.builtin = builtin
    }

    public var placeIDs: [String] { zones ?? [zone].compactMap { $0 } }
    public var placeNames: [String] { zoneNames ?? [zoneName] }
    public var isEnabled: Bool { enabled ?? true }
    public var isBuiltin: Bool { builtin ?? false }

    enum CodingKeys: String, CodingKey {
        case id, rev, zone, zones, kind, title, request, until, enabled, builtin
        case zoneName = "zone_name"
        case zoneNames = "zone_names"
    }
}

/// `POST /location/tasks`, `PUT /location/tasks/{id}`. `zone` repeats the first of `zones`
/// for a hub that knows one place only.
public struct ZoneTaskForm: Codable, Hashable, Sendable {
    public var zone: String
    public var zones: [String]
    public var kind: ZoneTransitionKind
    public var title: String
    public var request: String
    public var until: String?
    public var enabled: Bool

    public init(
        zones: [String], kind: ZoneTransitionKind, title: String, request: String, until: String? = nil,
        enabled: Bool = true
    ) {
        zone = zones.first ?? ""
        self.zones = zones
        self.kind = kind
        self.title = title
        self.request = request
        self.until = until
        self.enabled = enabled
    }
}

/// `PUT /location/tasks/{id}/enabled`: the switch alone.
public struct ZoneTaskSwitch: Codable, Hashable, Sendable {
    public var enabled: Bool

    public init(enabled: Bool) { self.enabled = enabled }
}

public struct ZoneTasksResponse: Codable, Hashable, Sendable {
    public var tasks: [ZoneTask]

    public init(tasks: [ZoneTask]) { self.tasks = tasks }
}

public struct ZoneTaskResponse: Codable, Hashable, Sendable {
    public var task: ZoneTask

    public init(task: ZoneTask) { self.task = task }
}

public struct LocationZonesResponse: Codable, Hashable, Sendable {
    public var zones: [LocationZone]
    /// The `source` values `PUT /location` takes; nil from an older hub, which knows
    /// `significant`, `region` and `manual` only.
    public var sources: [String]?

    public init(zones: [LocationZone], sources: [String]? = nil) {
        self.zones = zones
        self.sources = sources
    }
}

/// How the iPhone got a position: a significant location change, a zone's boundary, the user,
/// regular tracking's updates, or a visit (an arrival or a departure iOS noticed).
public enum LocationSource: String, Codable, Hashable, Sendable {
    case significant, region, manual, continuous, visit

    /// The sources every hub takes.
    public static let original: Set<String> = ["significant", "region", "manual"]
}

/// Whether regular tracking is on on the iPhone that sends a position (hub-api §15).
public enum LocationTracking: String, Codable, Hashable, Sendable {
    case regular, light
}

/// `PUT /location`: the position to keep, replacing the previous one. A visit carries its
/// arrival and, once the iPhone left, its departure; `tracking` and `battery` are filled as the
/// report leaves. An older hub ignores the fields it does not know.
public struct LocationFix: Codable, Hashable, Sendable {
    public var latitude: Double
    public var longitude: Double
    public var accuracyM: Double?
    public var recordedAt: Date
    public var source: LocationSource
    public var arrivedAt: Date?
    public var departedAt: Date?
    public var tracking: LocationTracking?
    /// 0 to 1, as `UIDevice.batteryLevel` gives it.
    public var battery: Double?
    /// The hub's request this fix answers (`LocateRequest`, hub-api §15); nil for any other.
    public var request: String?

    public init(
        latitude: Double, longitude: Double, accuracyM: Double?, recordedAt: Date, source: LocationSource,
        arrivedAt: Date? = nil, departedAt: Date? = nil, tracking: LocationTracking? = nil, battery: Double? = nil,
        request: String? = nil
    ) {
        self.latitude = latitude
        self.longitude = longitude
        self.accuracyM = accuracyM
        self.recordedAt = recordedAt
        self.source = source
        self.arrivedAt = arrivedAt
        self.departedAt = departedAt
        self.tracking = tracking
        self.battery = battery
        self.request = request
    }

    /// The fix as a hub that takes `sources` reads it: a source it does not know becomes
    /// `significant` (a visit then reads as one position, at its departure or its arrival).
    public func forHub(taking sources: Set<String>?) -> LocationFix {
        guard !(sources ?? LocationSource.original).contains(source.rawValue) else { return self }
        var plain = self
        plain.source = .significant
        plain.arrivedAt = nil
        plain.departedAt = nil
        return plain
    }

    enum CodingKeys: String, CodingKey {
        case latitude, longitude, source, tracking, battery, request
        case accuracyM = "accuracy_m"
        case recordedAt = "recorded_at"
        case arrivedAt = "arrived_at"
        case departedAt = "departed_at"
    }
}

public enum ZoneTransitionKind: String, Codable, Hashable, Sendable {
    case enter, exit
}

/// `POST /location/transitions`: the iPhone crossed a zone's boundary, with where it was then.
public struct ZoneTransitionIn: Codable, Hashable, Sendable {
    public var zone: String
    public var kind: ZoneTransitionKind
    public var at: Date
    public var position: LocationFix?

    public init(zone: String, kind: ZoneTransitionKind, at: Date, position: LocationFix?) {
        self.zone = zone
        self.kind = kind
        self.at = at
        self.position = position
    }
}

/// What the hub kept: the last position and the latest transitions, newest first.
public struct LocationState: Codable, Hashable, Sendable {
    public struct Last: Codable, Hashable, Sendable {
        public var latitude: Double
        public var longitude: Double
        public var accuracyM: Double?
        public var recordedAt: Date
        public var receivedAt: Date
        public var source: String
        /// 0 to 1, when the iPhone sent it (a newer app).
        public var battery: Double?

        public init(
            latitude: Double, longitude: Double, accuracyM: Double?, recordedAt: Date, receivedAt: Date, source: String,
            battery: Double? = nil
        ) {
            self.latitude = latitude
            self.longitude = longitude
            self.accuracyM = accuracyM
            self.recordedAt = recordedAt
            self.receivedAt = receivedAt
            self.source = source
            self.battery = battery
        }

        enum CodingKeys: String, CodingKey {
            case latitude, longitude, source, battery
            case accuracyM = "accuracy_m"
            case recordedAt = "recorded_at"
            case receivedAt = "received_at"
        }
    }

    public struct Transition: Codable, Hashable, Sendable {
        public var zone: String
        public var name: String
        public var home: Bool
        public var kind: String
        public var at: Date

        public init(zone: String, name: String, home: Bool, kind: String, at: Date) {
            self.zone = zone
            self.name = name
            self.home = home
            self.kind = kind
            self.at = at
        }
    }

    public var last: Last?
    public var transitions: [Transition]

    public init(last: Last? = nil, transitions: [Transition] = []) {
        self.last = last
        self.transitions = transitions
    }
}

public struct LocationResponse: Codable, Hashable, Sendable {
    public var location: LocationState

    public init(location: LocationState) { self.location = location }
}

/// `POST /location/tasks/{id}/run`: the task started now, by hand; the assistant answers in the chat.
public struct ZoneTaskRunResponse: Codable, Hashable, Sendable {
    public var task: ZoneTask
    public var startedAt: Date

    public init(task: ZoneTask, startedAt: Date) {
        self.task = task
        self.startedAt = startedAt
    }

    enum CodingKeys: String, CodingKey {
        case task
        case startedAt = "started_at"
    }
}

/// A position of the last three days in words (`GET /location/history`, docs/hub-api.md §15):
/// get_my_location's words from OpenStreetMap, each key only when the fix's accuracy tells it.
public struct PlaceWords: Codable, Hashable, Sendable {
    public struct Landmark: Codable, Hashable, Sendable {
        public var name: String
        public var kind: String?
        public var distanceM: Double?

        public init(name: String, kind: String? = nil, distanceM: Double? = nil) {
            self.name = name
            self.kind = kind
            self.distanceM = distanceM
        }

        enum CodingKeys: String, CodingKey {
            case name, kind
            case distanceM = "distance_m"
        }
    }

    public var precision: String?
    public var street: String?
    public var neighbourhood: String?
    public var district: String?
    public var town: String?
    public var postcode: String?
    public var country: String?
    public var landmark: Landmark?

    public init(
        precision: String? = nil, street: String? = nil, neighbourhood: String? = nil, district: String? = nil,
        town: String? = nil, postcode: String? = nil, country: String? = nil, landmark: Landmark? = nil
    ) {
        self.precision = precision
        self.street = street
        self.neighbourhood = neighbourhood
        self.district = district
        self.town = town
        self.postcode = postcode
        self.country = country
        self.landmark = landmark
    }

    /// « 99 Rue de Rivoli, Saint-Germain-l'Auxerrois, Paris »: the street, the neighbourhood (or the district)
    /// and the town, as far as they are known. The landmark comes first when there is one.
    public var line: String {
        var parts: [String] = []
        if let name = landmark?.name { parts.append(name) }
        if let street { parts.append(street) }
        if let around = neighbourhood ?? district { parts.append(around) }
        if let town, !parts.contains(town) { parts.append(town) }
        return parts.joined(separator: ", ")
    }
}

/// Consecutive positions at one place (`GET /location/history`, docs/hub-api.md §15): the
/// same zone, or within 250 m of its most precise fix (`latitude`, `longitude`). 500
/// positions at the office from 9 h to 18 h are one stay of `count` 500.
public struct LocationStay: Codable, Hashable, Identifiable, Sendable {
    public struct Zone: Codable, Hashable, Sendable {
        public var id: String
        public var name: String

        public init(id: String, name: String) {
            self.id = id
            self.name = name
        }
    }

    public var start: Date
    public var end: Date
    public var latitude: Double
    public var longitude: Double
    public var accuracyM: Double?
    public var count: Int
    /// In one of the zones (home, a spot, a named place): its name says the place.
    public var zone: Zone?
    /// Outside the zones, once the hub's OpenStreetMap lookup named it.
    public var address: PlaceWords?
    /// The way from one stay to the next (brief stays in a row), never named; nil from an
    /// older hub, which has no moves.
    public var moving: Bool?
    public var distanceM: Double?
    /// The move's points, oldest first, `[latitude, longitude]` each.
    public var path: [[Double]]?

    public var id: String { "\(Instant.format(start))|\(latitude)|\(longitude)" }

    public init(
        start: Date, end: Date, latitude: Double, longitude: Double, accuracyM: Double? = nil, count: Int = 1,
        zone: Zone? = nil, address: PlaceWords? = nil, moving: Bool? = nil, distanceM: Double? = nil,
        path: [[Double]]? = nil
    ) {
        self.start = start
        self.end = end
        self.latitude = latitude
        self.longitude = longitude
        self.accuracyM = accuracyM
        self.count = count
        self.zone = zone
        self.address = address
        self.moving = moving
        self.distanceM = distanceM
        self.path = path
    }

    public var isMove: Bool { moving ?? false }

    /// The place in words: the zone's name, else the address line; nil until named, and for a move.
    public var place: String? {
        if isMove { return nil }
        if let zone { return zone.name }
        if let line = address?.line, !line.isEmpty { return line }
        return nil
    }

    enum CodingKeys: String, CodingKey {
        case start, end, latitude, longitude, count, zone, address, moving, path
        case accuracyM = "accuracy_m"
        case distanceM = "distance_m"
    }
}

/// `GET /location/history?from&to&limit`: a page of stays, newest first. `nextTo` is the `to`
/// of the next, older page (nil: the period is whole). `pending` stays are still being named.
public struct LocationHistoryPage: Codable, Hashable, Sendable {
    public var stays: [LocationStay]
    public var from: Date
    public var to: Date
    public var nextTo: Date?
    public var retentionDays: Int
    public var pending: Int

    public init(
        stays: [LocationStay], from: Date, to: Date, nextTo: Date? = nil, retentionDays: Int = 3, pending: Int = 0
    ) {
        self.stays = stays
        self.from = from
        self.to = to
        self.nextTo = nextTo
        self.retentionDays = retentionDays
        self.pending = pending
    }

    enum CodingKeys: String, CodingKey {
        case stays, from, to, pending
        case nextTo = "next_to"
        case retentionDays = "retention_days"
    }
}

/// `GET /location/settings`: how many days of positions the hub keeps (0: the last one only),
/// and after how many hours of silence a phone on regular tracking is said lost (0: never; nil
/// from an older hub, which has no such watch).
public struct LocationHistorySettings: Codable, Hashable, Sendable {
    public var historyDays: Int
    public var defaultDays: Int
    public var maxDays: Int
    public var lostPhoneHours: Int?
    public var maxLostPhoneHours: Int?

    public init(
        historyDays: Int, defaultDays: Int = 3, maxDays: Int = 366, lostPhoneHours: Int? = nil,
        maxLostPhoneHours: Int? = nil
    ) {
        self.historyDays = historyDays
        self.defaultDays = defaultDays
        self.maxDays = maxDays
        self.lostPhoneHours = lostPhoneHours
        self.maxLostPhoneHours = maxLostPhoneHours
    }

    enum CodingKeys: String, CodingKey {
        case historyDays = "history_days"
        case defaultDays = "default_days"
        case maxDays = "max_days"
        case lostPhoneHours = "lost_phone_hours"
        case maxLostPhoneHours = "max_lost_phone_hours"
    }
}

/// `PUT /location/settings`: either or both.
public struct LocationHistorySettingsForm: Codable, Hashable, Sendable {
    public var historyDays: Int?
    public var lostPhoneHours: Int?

    public init(historyDays: Int? = nil, lostPhoneHours: Int? = nil) {
        self.historyDays = historyDays
        self.lostPhoneHours = lostPhoneHours
    }

    enum CodingKeys: String, CodingKey {
        case historyDays = "history_days"
        case lostPhoneHours = "lost_phone_hours"
    }
}
