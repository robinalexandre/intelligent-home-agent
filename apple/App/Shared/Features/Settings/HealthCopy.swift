import Foundation
import HubCore
import HubDesign

/// The words of Réglages › Santé (`Health.xcstrings`): what is read from Apple Health, where it
/// goes, and how to stop it.
enum HealthCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Health", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    static func name(_ type: HealthDataType) -> String {
        switch type {
        case .steps: string("health.type.steps")
        case .workout: string("health.type.workout")
        case .sleep: string("health.type.sleep")
        case .heartRate: string("health.type.heart_rate")
        case .restingHeartRate: string("health.type.resting_heart_rate")
        case .hrv: string("health.type.hrv")
        case .weight: string("health.type.weight")
        case .activeEnergy: string("health.type.active_energy")
        }
    }

    static func symbol(_ type: HealthDataType) -> String {
        switch type {
        case .steps: "figure.walk"
        case .workout: "figure.run"
        case .sleep: "bed.double.fill"
        case .heartRate: "heart.fill"
        case .restingHeartRate: "heart.text.square.fill"
        case .hrv: "waveform.path.ecg"
        case .weight: "scalemass.fill"
        case .activeEnergy: "flame.fill"
        }
    }
}
