import Foundation
import HubAPI
import HubCore
import HubDesign
import HubStore

/// Réglages' own words (`Settings.xcstrings`), and the French names of the values it shows.
enum SettingsCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Settings", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    static var title: String { string("settings.title") }

    static func title(_ section: SettingsRoute.Section) -> String {
        switch section {
        case .spaces: string("settings.section.spaces")
        case .features: string("settings.section.features")
        case .accounts: string("settings.section.accounts")
        case .notifications: string("settings.section.notifications")
        case .workout: string("settings.section.workout")
        case .meals: string("settings.section.meals")
        case .health: HealthCopy.string("health.title")
        case .sessions: string("settings.section.sessions")
        case .assistant: HubCapabilities.savedAssistantName
        case .security: string("settings.section.security")
        case .devices: string("settings.section.devices")
        case .data: string("settings.section.data")
        case .appearance: string("settings.section.appearance")
        case .updates: string("settings.section.updates")
        case .about: string("settings.section.about")
        }
    }

    /// How an install ended, for the line under Réglages › Mises à jour and the toast.
    static func updateResult(_ status: UpdateStatus) -> String {
        let version = status.version ?? ""
        return switch status.state {
        case .done: string("settings.updates.result.done \(version)")
        case .rolledBack: string("settings.updates.result.rolled_back \(version)")
        case .broken: string("settings.updates.result.broken \(version)")
        default: string("settings.updates.result.failed \(version)")
        }
    }

    static func launchScope(_ value: DeviceSettings.LaunchScope) -> String {
        switch value {
        case .all: CommonCopy.string("scope.all")
        case .pro: CommonCopy.string("scope.pro")
        case .perso: CommonCopy.string("scope.perso")
        case .lastUsed: string("settings.spaces.launch.last")
        }
    }

    static func appearance(_ value: Preferences.Appearance) -> String {
        switch value {
        case .system: string("settings.appearance.system")
        case .light: string("settings.appearance.light")
        case .dark: string("settings.appearance.dark")
        }
    }

    static func density(_ value: DeviceSettings.ListDensity) -> String {
        switch value {
        case .compact: string("settings.appearance.density.compact")
        case .comfortable: string("settings.appearance.density.comfortable")
        }
    }

    static func badge(_ value: BadgeCount) -> String {
        switch value {
        case .pro: string("settings.notifications.badge.pro")
        case .all: string("settings.notifications.badge.all")
        case .none: string("settings.notifications.badge.none")
        }
    }

    static func category(_ category: PushCategory) -> String {
        switch category {
        case .prAttention: string("settings.notifications.pr_attention")
        case .prComment: string("settings.notifications.pr_comment")
        case .prReady: string("settings.notifications.pr_ready")
        case .prFinal: string("settings.notifications.pr_final")
        case .reviewRequested: string("settings.notifications.review_requested")
        case .runFailed: string("settings.notifications.run_failed")
        case .deployWaiting: string("settings.notifications.deploy_waiting")
        case .issueUpdated: string("settings.notifications.issue_updated")
        case .handoffNew: string("settings.notifications.handoff_new")
        case .handoffNeedsYou: string("settings.notifications.handoff_needs_you")
        case .handoffDone: string("settings.notifications.handoff_done")
        case .reminderDue: string("settings.notifications.reminder_due")
        case .mealEstimated: string("settings.notifications.meal_estimated")
        case .chatReply: string("settings.notifications.chat_reply")
        case .chatProposal: string("settings.notifications.chat_proposal")
        }
    }

    /// The example under a category's switch, from DESIGN §11.1.
    static func detail(_ category: PushCategory) -> String {
        let key = "settings.notifications.\(category.rawValue).detail"
        return string(String.LocalizationValue(key))
    }

    static func machine(_ machine: String?) -> String {
        switch machine {
        case "mac": string("settings.security.machine.mac")
        case "windows": string("settings.security.machine.windows")
        case nil: string("settings.security.machine.none")
        case let other?: other
        }
    }

    static func platform(_ platform: DevicePlatform) -> String {
        switch platform {
        case .ios: "iOS"
        case .macos: "macOS"
        case .windows: "Windows"
        case .linux: "Linux"
        case .unknown: string("settings.devices.platform.unknown")
        }
    }

    static func biometryName(_ biometry: AppLock.Biometry) -> String {
        switch biometry {
        case .faceID: "Face ID"
        case .touchID: "Touch ID"
        case .opticID: "Optic ID"
        case .passcode, .unavailable: string("settings.lock.passcode")
        }
    }

    static func biometrySymbol(_ biometry: AppLock.Biometry) -> String {
        switch biometry {
        case .faceID: "faceid"
        case .touchID: "touchid"
        case .opticID: "opticid"
        case .passcode, .unavailable: "lock.fill"
        }
    }

    static func lockToggle(_ biometry: AppLock.Biometry) -> String {
        string("settings.security.lock \(biometryName(biometry))")
    }

    /// « 1 position », « 212 positions ».
    static func positions(_ count: Int) -> String {
        count > 1 ? string("settings.positions.count.other \(count)") : string("settings.positions.count.one \(count)")
    }

    /// The period menu and the setting: « Dernières 24 heures », « 30 derniers jours ».
    static func lastDays(_ days: Int) -> String {
        days == 1 ? string("settings.positions.days.one") : string("settings.positions.days.other \(days)")
    }

    /// What the hub keeps: « Dernière position seulement », « 3 jours », « 1 an ».
    static func keptDays(_ days: Int) -> String {
        switch days {
        case 0: string("settings.positions.keep.none")
        case 1: string("settings.positions.keep.one")
        case 365, 366: string("settings.positions.keep.year")
        default: string("settings.positions.keep.other \(days)")
        }
    }

    /// When a silent phone is told: « Jamais », « Après 6 h sans nouvelles ».
    static func lostPhoneHours(_ hours: Int) -> String {
        hours == 0 ? string("settings.positions.lostphone.never") : string("settings.positions.lostphone.hours \(hours)")
    }

    /// « il y a 2 heures · batterie 18 % »: the last known position's age and the phone's battery.
    static func lastKnown(_ last: LocationState.Last) -> String {
        var parts = [last.recordedAt.formatted(.relative(presentation: .named).locale(.hub))]
        if let battery = last.battery {
            parts.append(string("settings.positions.battery \(Int((battery * 100).rounded()))"))
        }
        return parts.joined(separator: " · ")
    }

    /// « Du 23 nov. au 26 nov. · 42 séjours », and « … » while older pages still come.
    static func periodLine(from: Date, to: Date, stays: Int, more: Bool) -> String {
        let style = Date.FormatStyle.dateTime.day().month(.abbreviated).locale(.hub)
        let line = string("settings.positions.period.line \(from.formatted(style)) \(to.formatted(style)) \(stays)")
        return more ? line + " …" : line
    }

    static func unlockTitle(_ biometry: AppLock.Biometry) -> String {
        string("settings.lock.unlock \(biometryName(biometry))")
    }

    static func skip(_ skip: RefreshSkip) -> String {
        switch skip {
        case .pcOnly: string("settings.data.skip.pc_only")
        case .notConfigured: string("settings.data.skip.not_configured")
        case .notAvailable, .unknown: string("settings.data.skip.not_available")
        }
    }

    static func bytes(_ count: Int) -> String {
        guard count > 0 else { return string("settings.data.cache.empty") }
        return count.formatted(.byteCount(style: .file).locale(.hub))
    }
}

extension APIError {
    /// The case of DESIGN §10 that Réglages shows for this error.
    func settingsErrorCase(lastSync: Date? = nil) -> ErrorCase {
        switch self {
        case .unauthorized, .notPaired: .unauthorized
        case .notFound: .notFound
        case .runsByItself: .runsByItself
        case .hostUnreachable: .hostUnreachable
        case .hostRefused(let detail): .hostRefused(detail: detail)
        case .nameTaken: .nameTaken
        case .changedElsewhere: .changedElsewhere
        case .tooLarge: .tooLarge
        case .invalid(let field, let detail): .invalid(field: field, detail: detail)
        case .rateLimited: .rateLimited
        case .upstream: .upstream(dataFrom: lastSync)
        case .offline: .offline
        case .timedOut, .server, .disabled: .server(lastSync: lastSync)
        default: .unknown
        }
    }
}

extension Outbox.Failure {
    /// Why the hub refused an outbox entry, in the words of DESIGN §10. The outbox keeps the
    /// API's code but not its `detail`, so a `422` says the hub refused the change without the
    /// field's own sentence.
    var settingsMessage: String {
        let error: ErrorCase? =
            switch code {
            case "not_found": .notFound
            case "runs_by_itself": .runsByItself
            case "host_unreachable": .hostUnreachable
            case "changed_elsewhere": .changedElsewhere
            case "too_large": .tooLarge
            case "unauthorized", "not_paired": .unauthorized
            case "rate_limited": .rateLimited
            case "upstream": .upstream(dataFrom: nil)
            case "offline": .offline
            case "timed_out", "server", "disabled": .server(lastSync: nil)
            default: nil
            }
        if let error { return ErrorCopy.message(for: error) }
        switch code {
        case "invalid", "bad_request": return SettingsCopy.string("settings.outbox.failure.invalid")
        case "forbidden": return SettingsCopy.string("settings.outbox.failure.forbidden")
        default:
            if let status, status >= 500 { return ErrorCopy.message(for: .server(lastSync: nil)) }
            return ErrorCopy.message(for: .unknown)
        }
    }
}
