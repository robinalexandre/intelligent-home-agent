#if canImport(HealthKit)
import Foundation
import HealthKit
import HubCore

/// What the app reads of each `HealthDataType`, and how a HealthKit object becomes the sample the
/// hub takes. Only figures and moments are kept: never the source app, the device or the place.
public enum HealthKitMapping {
    public static func sampleType(_ type: HealthDataType) -> HKSampleType {
        switch type {
        case .steps: HKQuantityType(.stepCount)
        case .workout: HKObjectType.workoutType()
        case .sleep: HKCategoryType(.sleepAnalysis)
        case .heartRate: HKQuantityType(.heartRate)
        case .restingHeartRate: HKQuantityType(.restingHeartRate)
        case .hrv: HKQuantityType(.heartRateVariabilitySDNN)
        case .weight: HKQuantityType(.bodyMass)
        case .activeEnergy: HKQuantityType(.activeEnergyBurned)
        }
    }

    /// What the permission sheet asks to read for a type: the workout's energy, distance and
    /// heart rate are part of reading workouts.
    public static func readTypes(_ type: HealthDataType) -> Set<HKObjectType> {
        guard type == .workout else { return [sampleType(type)] }
        var types: Set<HKObjectType> = [sampleType(.workout), sampleType(.activeEnergy), sampleType(.heartRate)]
        types.formUnion(distanceTypes)
        return types
    }

    static let distanceTypes: [HKQuantityType] = [
        HKQuantityType(.distanceWalkingRunning), HKQuantityType(.distanceCycling), HKQuantityType(.distanceSwimming),
        HKQuantityType(.distanceRowing), HKQuantityType(.distancePaddleSports), HKQuantityType(.distanceSkatingSports),
        HKQuantityType(.distanceDownhillSnowSports), HKQuantityType(.distanceCrossCountrySkiing),
    ]

    /// How a type's cumulative or averaged statistic is taken, for the hourly ones.
    public static func options(_ type: HealthDataType) -> HKStatisticsOptions {
        type == .heartRate ? .discreteAverage : .cumulativeSum
    }

    public static let beatsPerMinute = HKUnit.count().unitDivided(by: .minute())
    static let milliseconds = HKUnit.secondUnit(with: .milli)

    /// One hour of steps, active energy or heart rate; `nil` for an hour with nothing in it.
    public static func hourly(_ statistics: HKStatistics, as type: HealthDataType) -> HealthSample? {
        let quantity = type == .heartRate ? statistics.averageQuantity() : statistics.sumQuantity()
        guard let quantity else { return nil }
        let value: Double =
            switch type {
            case .steps: quantity.doubleValue(for: .count())
            case .activeEnergy: quantity.doubleValue(for: .kilocalorie())
            default: quantity.doubleValue(for: beatsPerMinute)
            }
        guard value > 0, value.isFinite else { return nil }
        return HealthSample(
            id: HealthDataType.hourlyID(type, hourStart: statistics.startDate), type: type,
            start: statistics.startDate, end: statistics.endDate, value: value.rounded(toPlaces: 1))
    }

    /// The samples of an anchored read, each under its HealthKit UUID; one that is not of the
    /// kind asked for, or has no usable value, is left out.
    public static func samples(_ objects: [HKSample], as type: HealthDataType) -> [HealthSample] {
        objects.compactMap { sample(from: $0, as: type) }
    }

    public static func sample(from object: HKSample, as type: HealthDataType) -> HealthSample? {
        let id = object.uuid.uuidString
        switch type {
        case .weight:
            guard let q = object as? HKQuantitySample else { return nil }
            return point(id, type, q, q.quantity.doubleValue(for: .gramUnit(with: .kilo)))
        case .restingHeartRate:
            guard let q = object as? HKQuantitySample else { return nil }
            return point(id, type, q, q.quantity.doubleValue(for: beatsPerMinute))
        case .hrv:
            guard let q = object as? HKQuantitySample else { return nil }
            return point(id, type, q, q.quantity.doubleValue(for: milliseconds))
        case .sleep:
            guard let c = object as? HKCategorySample, let stage = sleepStage(c.value) else { return nil }
            return HealthSample(id: id, type: type, start: c.startDate, end: c.endDate, stage: stage)
        case .workout:
            guard let w = object as? HKWorkout else { return nil }
            return workout(id, w)
        case .steps, .activeEnergy, .heartRate:
            return nil
        }
    }

    private static func point(_ id: String, _ type: HealthDataType, _ sample: HKQuantitySample, _ value: Double)
        -> HealthSample?
    {
        guard value.isFinite, value > 0 else { return nil }
        return HealthSample(
            id: id, type: type, start: sample.startDate, end: sample.endDate, value: value.rounded(toPlaces: 2))
    }

    public static func sleepStage(_ value: Int) -> HealthSleepStage? {
        switch HKCategoryValueSleepAnalysis(rawValue: value) {
        case .inBed: .inBed
        case .awake: .awake
        case .asleepUnspecified: .asleep
        case .asleepCore: .core
        case .asleepDeep: .deep
        case .asleepREM: .rem
        default: nil
        }
    }

    private static func workout(_ id: String, _ workout: HKWorkout) -> HealthSample? {
        guard workout.endDate > workout.startDate else { return nil }
        let energy = workout.statistics(for: HKQuantityType(.activeEnergyBurned))?.sumQuantity()?
            .doubleValue(for: .kilocalorie())
        let meters = distanceTypes.lazy.compactMap { workout.statistics(for: $0)?.sumQuantity() }.first?
            .doubleValue(for: .meter())
        let heart = workout.statistics(for: HKQuantityType(.heartRate))?.averageQuantity()?
            .doubleValue(for: beatsPerMinute)
        return HealthSample(
            id: id, type: .workout, start: workout.startDate, end: workout.endDate,
            sport: sport(workout.workoutActivityType),
            caloriesKcal: energy.flatMap { $0 > 0 ? $0.rounded(toPlaces: 0) : nil },
            distanceKm: meters.flatMap { $0 > 0 ? ($0 / 1000).rounded(toPlaces: 3) : nil },
            heartRateAvgBpm: heart.flatMap { $0 >= 20 ? $0.rounded(toPlaces: 0) : nil })
    }

    /// The sport as the hub names it (lowercase words, the ones Withings' workouts use too, so the
    /// same session found in both reads as one); anything else is "other".
    public static func sport(_ activity: HKWorkoutActivityType) -> String {
        switch activity {
        case .running: "run"
        case .walking: "walk"
        case .hiking: "hiking"
        case .cycling: "bicycling"
        case .swimming: "swimming"
        case .yoga: "yoga"
        case .pilates: "pilates"
        case .traditionalStrengthTraining, .functionalStrengthTraining: "lift weights"
        case .highIntensityIntervalTraining, .crossTraining, .mixedCardio: "fitness"
        case .elliptical: "elliptical"
        case .rowing: "rowing"
        case .dance, .socialDance, .cardioDance: "dancing"
        case .tennis: "tennis"
        case .tableTennis: "table tennis"
        case .badminton: "badminton"
        case .squash: "squash"
        case .basketball: "basketball"
        case .soccer: "soccer"
        case .volleyball: "volleyball"
        case .rugby: "rugby"
        case .golf: "golf"
        case .boxing, .kickboxing: "boxing"
        case .martialArts: "martial arts"
        case .surfingSports: "surf"
        case .downhillSkiing, .crossCountrySkiing, .snowboarding: "skiing"
        case .skatingSports: "skating"
        case .stairClimbing, .stairs: "stairs"
        case .climbing: "climbing"
        case .sailing: "sailing"
        case .jumpRope: "jump rope"
        case .flexibility: "stretching"
        default: "other"
        }
    }
}

extension Double {
    fileprivate func rounded(toPlaces places: Int) -> Double {
        let scale = pow(10.0, Double(places))
        return (self * scale).rounded() / scale
    }
}
#endif
