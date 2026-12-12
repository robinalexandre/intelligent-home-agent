import Foundation

/// What the app may read from Apple Health and send to the paired hub (hub-api.md §32). The raw
/// value is the name the hub knows the type by. Each is read only once the person ticked it.
public enum HealthDataType: String, CaseIterable, Codable, Hashable, Sendable, Identifiable {
    case steps
    case workout
    case sleep
    case heartRate = "heart_rate"
    case restingHeartRate = "resting_heart_rate"
    case hrv
    case weight
    case activeEnergy = "active_energy"

    public var id: String { rawValue }

    /// Steps, active energy and the heart rate are sent as hourly totals or averages, which
    /// HealthKit counts across the iPhone and the watch without counting a walk twice; the others
    /// are sent sample by sample under the HealthKit sample's own UUID.
    public var isHourly: Bool {
        switch self {
        case .steps, .activeEnergy, .heartRate: true
        case .workout, .sleep, .restingHeartRate, .hrv, .weight: false
        }
    }

    /// The hourly sample's id: its type and its hour, so sending an hour again replaces it.
    public static func hourlyID(_ type: HealthDataType, hourStart: Date) -> String {
        "hour:\(type.rawValue):\(Int(hourStart.timeIntervalSince1970))"
    }
}

public enum HealthSleepStage: String, Codable, Hashable, Sendable {
    case inBed = "in_bed"
    case awake
    case asleep
    case core
    case deep
    case rem
}

/// One sample as the hub takes it (`POST /health/samples`). No device name, source app or place:
/// nothing but the figure and its moment.
public struct HealthSample: Encodable, Hashable, Sendable {
    public var id: String
    public var type: HealthDataType
    public var start: Date
    public var end: Date
    public var value: Double?
    public var stage: HealthSleepStage?
    public var sport: String?
    public var caloriesKcal: Double?
    public var distanceKm: Double?
    public var heartRateAvgBpm: Double?

    public init(
        id: String, type: HealthDataType, start: Date, end: Date, value: Double? = nil,
        stage: HealthSleepStage? = nil, sport: String? = nil, caloriesKcal: Double? = nil,
        distanceKm: Double? = nil, heartRateAvgBpm: Double? = nil
    ) {
        self.id = id
        self.type = type
        self.start = start
        self.end = end
        self.value = value
        self.stage = stage
        self.sport = sport
        self.caloriesKcal = caloriesKcal
        self.distanceKm = distanceKm
        self.heartRateAvgBpm = heartRateAvgBpm
    }

    enum CodingKeys: String, CodingKey {
        case id, type, start, end, value, stage, sport
        case caloriesKcal = "calories_kcal"
        case distanceKm = "distance_km"
        case heartRateAvgBpm = "heart_rate_avg_bpm"
    }
}

/// `POST /health/samples`: at most `HealthPage.defaultBatch` samples.
public struct HealthSampleBatch: Encodable, Sendable {
    public var samples: [HealthSample]

    public init(samples: [HealthSample]) { self.samples = samples }
}

/// `POST /health/deleted`: the samples the person deleted in Apple Health.
public struct HealthDeleted: Encodable, Sendable {
    public var ids: [String]

    public init(ids: [String]) { self.ids = ids }
}

/// `GET /health`: what the hub takes and what it holds.
public struct HealthPage: Decodable, Sendable {
    public static let defaultBatch = 500

    public var types: [String]
    public var maxBatch: Int
    /// Per type, how many samples the hub holds.
    public var held: [String: Int]

    public init(types: [String] = [], maxBatch: Int = HealthPage.defaultBatch, held: [String: Int] = [:]) {
        self.types = types
        self.maxBatch = maxBatch
        self.held = held
    }

    /// The types this hub takes that this app knows; one it does not know is left out.
    public var offered: [HealthDataType] { types.compactMap(HealthDataType.init(rawValue:)) }

    enum CodingKeys: String, CodingKey { case types, held, maxBatch = "max_batch" }

    private struct Held: Decodable { var samples: Int? }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        types = (try? c.decodeIfPresent([String].self, forKey: .types)) ?? []
        let batch = (try? c.decodeIfPresent(Int.self, forKey: .maxBatch)) ?? Self.defaultBatch
        maxBatch = min(max(batch, 1), Self.defaultBatch)
        let raw = (try? c.decodeIfPresent([String: Held].self, forKey: .held)) ?? [:]
        held = raw.compactMapValues(\.samples)
    }
}

/// `POST /health/samples`' answer.
public struct HealthStored: Decodable, Sendable {
    public var stored: Int
}

/// `POST /health/deleted`'s answer.
public struct HealthDeletedCount: Decodable, Sendable {
    public var deleted: Int
}
