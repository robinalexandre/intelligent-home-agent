#if canImport(HealthKit)
import Foundation
import HealthKit
import HubCore
import Testing

@testable import HubHealth

@Suite("How a HealthKit object becomes what the hub takes")
struct HealthKitMappingTests {
    private let start = Date(timeIntervalSince1970: 1_765_526_400)

    @Test("A weigh-in keeps its UUID, in kilos")
    func weight() throws {
        let sample = HKQuantitySample(
            type: HKQuantityType(.bodyMass), quantity: HKQuantity(unit: .gramUnit(with: .kilo), doubleValue: 71.234),
            start: start, end: start)
        let mapped = try #require(HealthKitMapping.sample(from: sample, as: .weight))
        #expect(mapped.id == sample.uuid.uuidString && mapped.type == .weight)
        #expect(mapped.value == 71.23)
    }

    @Test("Resting heart rate is in beats a minute and HRV in milliseconds")
    func heart() throws {
        let beats = HKQuantitySample(
            type: HKQuantityType(.restingHeartRate), quantity: HKQuantity(unit: HealthKitMapping.beatsPerMinute, doubleValue: 52),
            start: start, end: start)
        #expect(HealthKitMapping.sample(from: beats, as: .restingHeartRate)?.value == 52)
        let hrv = HKQuantitySample(
            type: HKQuantityType(.heartRateVariabilitySDNN),
            quantity: HKQuantity(unit: .secondUnit(with: .milli), doubleValue: 61.2), start: start, end: start)
        #expect(HealthKitMapping.sample(from: hrv, as: .hrv)?.value == 61.2)
    }

    @Test("A sample of another kind than the one read is left out, and a zero weight too")
    func wrongKind() {
        let sample = HKQuantitySample(
            type: HKQuantityType(.bodyMass), quantity: HKQuantity(unit: .gramUnit(with: .kilo), doubleValue: 0), start: start,
            end: start)
        #expect(HealthKitMapping.sample(from: sample, as: .weight) == nil)
        #expect(HealthKitMapping.sample(from: sample, as: .sleep) == nil)
        #expect(HealthKitMapping.sample(from: sample, as: .steps) == nil)
    }

    @Test("Sleep stages, with in bed and awake kept apart from sleep")
    func sleep() throws {
        #expect(HealthKitMapping.sleepStage(HKCategoryValueSleepAnalysis.asleepCore.rawValue) == .core)
        #expect(HealthKitMapping.sleepStage(HKCategoryValueSleepAnalysis.asleepDeep.rawValue) == .deep)
        #expect(HealthKitMapping.sleepStage(HKCategoryValueSleepAnalysis.asleepREM.rawValue) == .rem)
        #expect(HealthKitMapping.sleepStage(HKCategoryValueSleepAnalysis.asleepUnspecified.rawValue) == .asleep)
        #expect(HealthKitMapping.sleepStage(HKCategoryValueSleepAnalysis.awake.rawValue) == .awake)
        #expect(HealthKitMapping.sleepStage(HKCategoryValueSleepAnalysis.inBed.rawValue) == .inBed)
        #expect(HealthKitMapping.sleepStage(99) == nil)
        let night = HKCategorySample(
            type: HKCategoryType(.sleepAnalysis), value: HKCategoryValueSleepAnalysis.asleepDeep.rawValue, start: start,
            end: start.addingTimeInterval(3600))
        let mapped = try #require(HealthKitMapping.sample(from: night, as: .sleep))
        #expect(mapped.stage == .deep && mapped.value == nil && mapped.end == start.addingTimeInterval(3600))
    }

    @Test("A workout is named as the hub names sports, with no figure it did not measure")
    func workout() throws {
        let workout = HKWorkout(activityType: .running, start: start, end: start.addingTimeInterval(1800))
        let mapped = try #require(HealthKitMapping.sample(from: workout, as: .workout))
        #expect(mapped.sport == "run" && mapped.caloriesKcal == nil && mapped.distanceKm == nil)
        #expect(HealthKitMapping.sport(.traditionalStrengthTraining) == "lift weights")
        #expect(HealthKitMapping.sport(.bowling) == "other")
        let empty = HKWorkout(activityType: .yoga, start: start, end: start)
        #expect(HealthKitMapping.sample(from: empty, as: .workout) == nil)
    }

    @Test("Reading a workout asks for its energy, distance and heart rate too; the others only themselves")
    func readTypes() {
        #expect(HealthKitMapping.readTypes(.workout).contains(HKQuantityType(.activeEnergyBurned)))
        #expect(HealthKitMapping.readTypes(.workout).contains(HKQuantityType(.distanceCycling)))
        #expect(HealthKitMapping.readTypes(.steps) == [HKQuantityType(.stepCount)])
        #expect(HealthKitMapping.options(.heartRate) == .discreteAverage)
        #expect(HealthKitMapping.options(.steps) == .cumulativeSum)
        for type in HealthDataType.allCases { _ = HealthKitMapping.sampleType(type) }
    }
}
#endif
