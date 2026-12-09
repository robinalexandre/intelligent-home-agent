import Foundation
import HubAPI
import HubCore
import HubStore
import UserNotifications

/// Mock mode only (ARCHITECTURE §9.2), for screenshots that cannot tap:
/// `-SettingsOpen <section|outbox|pair>` opens Réglages on that screen, and
/// `-SettingsDemo <flag,flag…>` sets up a state:
/// - `outbox`: one write waiting and one the hub refused;
/// - `sheet`: Réglages presented as the sheet it is on iPhone;
/// - `lock-on`: the Pro lock turned on and open; `locked`: turned on and locked, with
///   `-SettingsOpen lock` showing the cover of a locked Pro screen;
/// - `refused`: the notice after a refused authentication;
/// - `expired`: the pairing code already expired;
/// - `denied`, `not-asked`, `unregistered`: the three notices of Notifications.
/// `-SettingsConfigure <feature>` and `-SettingsFill 1` open Fonctionnalités with a feature's
/// Configure sheet or the remote browser's fill sheet presented; `-SettingsScrollTo <feature>`
/// scrolls it to that feature's row.
@MainActor
enum SettingsDemo {
    enum Flag: String, CaseIterable {
        case outbox, sheet, locked, refused, expired, denied, unregistered
        case lockOn = "lock-on"
        case notAsked = "not-asked"
    }

    private static var prepared = false

    static func flags(model: AppModel, arguments: [String] = ProcessInfo.processInfo.arguments) -> Set<Flag> {
        guard model.mode.isMock, let raw = value("SettingsDemo", in: arguments) else { return [] }
        return Set(raw.split(separator: ",").compactMap { Flag(rawValue: String($0)) })
    }

    static func has(_ flag: Flag, model: AppModel) -> Bool {
        flags(model: model).contains(flag)
    }

    static func openedRoute(model: AppModel, arguments: [String] = ProcessInfo.processInfo.arguments) -> SettingsRoute? {
        guard model.mode.isMock, let raw = value("SettingsOpen", in: arguments) else { return nil }
        switch raw {
        case "outbox": return .outbox
        case "pair": return .pairDevice
        case "places": return .places
        case "followups": return .followUps
        case "sentinel": return .sentinel
        case "approvals": return .approvals
        case "mails": return .mailsHome
        case "mailsend": return .mailSend
        case "portrait": return .portrait
        case "dreams": return .dreams
        default: return SettingsRoute.Section(rawValue: raw).map { .section($0) }
        }
    }

    private static var configureShown = false
    private static var fillShown = false

    /// `-SettingsConfigure <feature>`: Fonctionnalités opens that feature's Configure sheet, once.
    static func configureOnLaunch(model: AppModel, arguments: [String] = ProcessInfo.processInfo.arguments) -> String? {
        guard model.mode.isMock, !configureShown, let name = value("SettingsConfigure", in: arguments) else { return nil }
        configureShown = true
        return name
    }

    private static var scrolled = false

    /// `-SettingsScrollTo <feature>`: Fonctionnalités scrolls that feature's row to the top, once.
    static func scrollOnLaunch(model: AppModel, arguments: [String] = ProcessInfo.processInfo.arguments) -> String? {
        guard model.mode.isMock, !scrolled, let name = value("SettingsScrollTo", in: arguments) else { return nil }
        scrolled = true
        return name
    }

    /// `-SettingsFill 1`: Fonctionnalités opens the remote browser's fill sheet, once.
    static func fillOnLaunch(model: AppModel, arguments: [String] = ProcessInfo.processInfo.arguments) -> Bool {
        guard model.mode.isMock, !fillShown, value("SettingsFill", in: arguments) == "1" else { return false }
        fillShown = true
        return true
    }

    /// `-SettingsOpen lock`: the root shows a locked Pro screen's cover instead.
    static func showsLockCover(model: AppModel, arguments: [String] = ProcessInfo.processInfo.arguments) -> Bool {
        model.mode.isMock && value("SettingsOpen", in: arguments) == "lock"
    }

    static func prepare(model: AppModel, settings: SettingsStore, arguments: [String] = ProcessInfo.processInfo.arguments) async {
        let flags = flags(model: model, arguments: arguments)
        guard !flags.isEmpty, !prepared else { return }
        prepared = true
        if flags.contains(.lockOn) || flags.contains(.locked) {
            model.appLock.demo(enabled: true, locked: flags.contains(.locked), refuses: flags.contains(.refused))
        }
        if flags.contains(.sheet) { model.router.sheet = .settings(.root) }
        if flags.contains(.outbox) {
            await seedOutbox(model.repository.stores.outbox)
            await settings.refreshLocal()
        }
    }

    static func authorization(model: AppModel) -> UNAuthorizationStatus? {
        let flags = flags(model: model)
        if flags.contains(.denied) { return .denied }
        if flags.contains(.notAsked) { return .notDetermined }
        if flags.contains(.unregistered) { return .authorized }
        return nil
    }

    /// The code as the server gave it, or already expired for `-SettingsDemo expired`.
    static func pairingCode(_ code: PairingCode, model: AppModel) -> PairingCode {
        guard has(.expired, model: model) else { return code }
        var expired = code
        expired.expiresAt = HubClock.now.addingTimeInterval(-1)
        return expired
    }

    /// Two writes as they look after a spell offline: the meal refused (`422`), the workout
    /// still waiting behind a connection that dropped.
    static func seedOutbox(_ outbox: Outbox, now: Date = HubClock.now) async {
        let meal = RequestDescriptor(method: .post, path: "/meals", body: Data("{}".utf8), idempotencyKey: "demo-meal")
        let log = RequestDescriptor(method: .post, path: "/logs", body: Data("{}".utf8), idempotencyKey: "demo-log")
        _ = try? await outbox.enqueue(meal, label: SettingsCopy.string("settings.demo.meal"), at: now.addingTimeInterval(-2 * 3600))
        _ = try? await outbox.enqueue(log, label: SettingsCopy.string("settings.demo.log"), at: now.addingTimeInterval(-40 * 60))
        _ = await outbox.flush(using: DemoClient(), at: { now })
    }

    private static func value(_ key: String, in arguments: [String]) -> String? {
        guard let index = arguments.firstIndex(of: "-\(key)"), arguments.index(after: index) < arguments.endIndex else { return nil }
        return arguments[arguments.index(after: index)]
    }

    /// Refuses the meal, then loses the connection.
    private struct DemoClient: HubClientProtocol {
        func fetch<Response: Sendable>(_ endpoint: Endpoint<Response>, ifNoneMatch etag: String?) async throws(APIError) -> Fetched<Response> {
            throw .offline
        }

        func perform(_ request: RequestDescriptor) async throws(APIError) -> RawResponse {
            if request.path == "/meals" { throw .tooLarge }
            throw .offline
        }
    }
}
