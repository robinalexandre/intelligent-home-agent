import Foundation
import HubAPI
import HubCore
import HubIntents
import HubStore
import Observation
import UserNotifications
import WidgetKit
import os

#if os(iOS)
    import UIKit
#elseif os(macOS)
    import AppKit
#endif

/// APNs registration, categories and actions, silent pushes and the badge (ARCHITECTURE §8,
/// DESIGN §11.1). Onboarding (A7) asks for the authorization; Réglages (A22) reads
/// `authorization` and calls `syncRegistration()` after a toggle changes.
@Observable @MainActor
final class Notifications {
    enum Authorization: Sendable, Hashable {
        case notDetermined
        case denied
        case authorized
        /// Delivered quietly to the Notification Center until the person keeps them.
        case provisional
    }

    private(set) var authorization: Authorization = .notDetermined
    /// The server holds this device's current token and categories.
    private(set) var isRegistered = false
    /// The last registration failure, for Réglages › Notifications.
    private(set) var registrationError: APIError?
    /// The PR whose "Fusionner" was pressed: its detail presents the merge confirmation once.
    var pendingMerge: String?

    @ObservationIgnored private weak var model: AppModel?
    @ObservationIgnored private var deviceToken: String?
    @ObservationIgnored private var watchers: [Task<Void, Never>] = []
    @ObservationIgnored private var activation: (any NSObjectProtocol)?
    @ObservationIgnored private let center = UNUserNotificationCenter.current()
    @ObservationIgnored private let log = Logger(subsystem: "lineup", category: "notifications")

    /// Called for each model, before any window (a silent push or a button can launch the app
    /// in the background): declares the categories, takes the APNs token and the responses that
    /// waited in the relay, and registers with APNs whenever the device is paired: a token needs
    /// no permission, so silent pushes refresh the cache even when alerts are off.
    func start(model: AppModel) async {
        guard self.model == nil else { return }
        assert(NotificationCategory.timerDone.rawValue == TimerAlarms.category && NotificationResponse.timerKeyInfo == TimerAlarms.keyInfo)
        self.model = model
        NotificationActionContext.use(model.repository)
        center.setNotificationCategories(Self.categories(offering: model.capabilities.offersButton))
        // A feature turned off on the hub keeps no button on its notifications, and the
        // widgets redraw without it (hub-api.md §2.5).
        model.capabilities.onChange = { [weak self, weak model] in
            guard let self, let model else { return }
            center.setNotificationCategories(Self.categories(offering: model.capabilities.offersButton))
            WidgetCenter.shared.reloadAllTimelines()
        }
        NotificationCenterRelay.shared.attach(self)
        SilentPushInbox.shared.attach(self)
        await refreshAuthorization()
        watch(model)
        watchActivation()
    }

    /// The model was replaced by a pairing: the next one's notifications have taken over.
    func stop() {
        for watcher in watchers { watcher.cancel() }
        watchers = []
        if let activation { NotificationCenter.default.removeObserver(activation) }
        activation = nil
        model = nil
    }

    func requestAuthorization() async -> Bool {
        let granted = (try? await center.requestAuthorization(options: [.alert, .badge, .sound, .providesAppNotificationSettings])) ?? false
        await refreshAuthorization()
        if granted {
            registerForRemoteNotifications()
            await syncRegistration()
        }
        return granted
    }

    func refreshAuthorization() async {
        let status = await center.notificationSettings().authorizationStatus
        authorization =
            switch status {
            case .authorized, .ephemeral: .authorized
            case .provisional: .provisional
            case .denied: .denied
            default: .notDetermined
            }
    }

    /// The permission may have changed in the system's Settings while the app was away.
    private func authorizationMayHaveChanged() async {
        let before = authorization
        await refreshAuthorization()
        guard authorization != before, authorization == .authorized || authorization == .provisional else { return }
        registerForRemoteNotifications()
        await syncRegistration()
    }

    func registerForRemoteNotifications() {
        #if os(iOS)
            UIApplication.shared.registerForRemoteNotifications()
        #elseif os(macOS)
            NSApplication.shared.registerForRemoteNotifications()
        #endif
    }

    func didRegister(deviceToken: Data) async {
        self.deviceToken = deviceToken.map { String(format: "%02x", $0) }.joined()
        await syncRegistration()
    }

    func didFailToRegister(_ error: any Error) {
        log.error("APNs registration failed: \(error.localizedDescription, privacy: .public)")
        isRegistered = false
    }

    /// Sends the token with this device's categories, Azure DevOps and badge choices
    /// (`PUT /devices/me/push`). Not queued: a stale registration is worth nothing, and the
    /// next launch or the next pairing sends it again.
    func syncRegistration() async {
        guard let model, let deviceToken, case .paired = model.pairing else { return }
        let preferences = await model.repository.stores.preferences.value
        let registration = PushRegistration(
            apnsToken: deviceToken, environment: Self.environment,
            bundleID: Bundle.main.bundleIdentifier ?? "org.example.lineup",
            locale: HubLanguage.locale.identifier(.bcp47), categories: preferences.categories,
            hideWorkTitles: preferences.hideWorkTitles, badge: preferences.badge)
        do {
            let answer = try await model.repository.client.send(Routes.Devices.registerPush(registration))
            if let relayHub = answer.relayHub { try? model.repository.stores.keychain.saveRelayHub(relayHub) }
            isRegistered = true
            registrationError = nil
        } catch {
            isRegistered = false
            registrationError = error
            log.error("Push registration refused: \(error.code, privacy: .public)")
        }
        await updateBadge()
    }

    /// Stops the pushes to this device (`DELETE /devices/me/push`), before unpairing.
    func unregister() async {
        guard let model else { return }
        _ = try? await model.repository.client.send(Routes.Devices.unregisterPush())
        isRegistered = false
        removeDelivered()
    }

    /// The notifications on screen and the badge, which may hold Pro or Azure DevOps text.
    func removeDelivered() {
        center.removeAllDeliveredNotifications()
        Task { try? await center.setBadgeCount(0) }
    }

    /// A silent push: refresh what `hub.changed` names, clear what `hub.cleared` names.
    func handleSilentPush(_ userInfo: [AnyHashable: Any]) async {
        let relayHub = NotificationActionContext.pairedRelayHub()
        guard let refresh = SilentRefresh(userInfo: userInfo, pairedRelayHub: relayHub) else { return }
        await apply(refresh)
    }

    /// The hub asks where the iPhone is (`LocateRequest`): one fix, sent with the request's id.
    func locate(_ request: LocateRequest) async {
        guard let model, case .paired = model.pairing else { return }
        await model.location.locate(request: request.id)
    }

    func apply(_ refresh: SilentRefresh) async {
        let cleared = Set(refresh.cleared)
        removeDelivered { NotificationSweep.cleared(cleared, in: $0) }
        guard let model, case .paired = model.pairing else { return }
        // The hub has not heard from this iPhone for hours (a lost phone, hub_lost_phone.py).
        if refresh.changed.contains("location") { await model.location.ping() }
        await withDiscardingTaskGroup { group in
            for list in refresh.lists {
                let refresh = Self.refresher(for: list, in: model)
                group.addTask { await refresh() }
            }
            group.addTask { await model.overview.refresh() }
        }
        WidgetCenter.shared.reloadAllTimelines()
        await updateBadge()
    }

    /// The badge is the "À traiter" count of the chosen spaces (DESIGN §11.1). Until the
    /// overview is loaded, the badge the last push carried stays.
    func updateBadge() async {
        guard let model else { return }
        let badge = await model.repository.stores.preferences.value.badge
        guard let counts = model.overview.state.value?.counts else {
            if badge == .none { try? await center.setBadgeCount(0) }
            return
        }
        let count =
            switch badge {
            case .pro: counts.proAttention
            case .all: counts.proAttention + counts.persoAttention
            case .none: 0
            }
        try? await center.setBadgeCount(count)
    }

    /// A push about an item on screen: the screen already says it.
    func isShowing(_ payload: PushPayload?) -> Bool {
        guard let model, let link = payload?.openURL else { return false }
        return Self.shownLinks(in: model.router).contains(link)
    }

    /// Removes the delivered notifications of the items now on screen.
    private func clearDelivered(opening links: Set<URL>) {
        removeDelivered { NotificationSweep.opening(links, in: $0) }
    }

    private func removeDelivered(_ pick: @escaping @Sendable ([DeliveredNotification]) -> [String]) {
        Task {
            let delivered = await center.deliveredNotifications().map {
                DeliveredNotification(identifier: $0.request.identifier, userInfo: $0.request.content.userInfo)
            }
            let ids = pick(delivered)
            if !ids.isEmpty { center.removeDeliveredNotifications(withIdentifiers: ids) }
        }
    }

    // MARK: Responses

    /// A tap or a button, from the relay.
    func handle(_ response: NotificationResponse) async {
        guard let model else { return }
        if response.isDefaultTap, response.category == .timerDone {
            await open(Self.timersLink)
            return
        }
        var payload = response.payload
        if let known = payload, known.id == nil {
            do {
                payload = try await known.resolved(using: model.repository.client)
            } catch {
                log.error("Notification \(known.notificationID, privacy: .public) unresolved: \(error.code, privacy: .public)")
                if response.isDefaultTap || response.action?.opensApp == true {
                    await reveal(Self.list(for: known.kind))
                } else if response.action != nil {
                    await postFailure(error, about: response, payload: known)
                }
                return
            }
        }
        if response.isDefaultTap {
            await open(payload?.openURL)
            return
        }
        guard let action = response.action else { return }
        let plan = NotificationActionPlanner().plan(
            action, payload: payload, title: response.title, text: response.text, timerKey: response.timerKey)
        switch plan {
        case .open(let url):
            await open(url)
        case .merge(let url):
            pendingMerge = payload?.id
            await open(url)
        case .sendToSession(let url):
            await open(url)
            if let payload, let id = payload.id { await presentSendToSession(kind: payload.kind, id: id) }
        case .timer(let action, let key):
            if action == .stopTimer { model.timers.dismiss(key) } else { model.timers.addMinute(key) }
        case .write:
            if let payload { await runInBackground(action, payload: payload, response: response) }
        case .nothing:
            break
        }
    }

    /// "Envoyer à la session" from a push: the item's likeliest message (its red CI, its conflict,
    /// its latest comment) in the send sheet, over the item. Nothing leaves before the sheet's tap.
    private func presentSendToSession(kind: PushKind, id: String) async {
        guard let model, model.capabilities.sendsToSessions else { return }
        if model.dev.activity == nil { await model.dev.refresh() }
        let request: SessionMessageDraftRequest?
        switch kind.attentionKind {
        case .build:
            request = model.dev.run(id).map { SessionMessageDraftRequest.suggested(for: $0) } ?? .failedRun(id)
        case .pr:
            request = model.dev.pullRequest(id).flatMap { SessionMessageDraftRequest.suggested(for: $0, commentFirst: kind == .prComment) }
        default:
            request = nil
        }
        if let request { model.router.open(.dev(.sendToSession(request))) }
    }

    /// Runs the button's App Intent, then refreshes what it changed. A refusal from the server
    /// comes back as a notification, since there is no screen to show it on.
    private func runInBackground(_ action: NotificationAction, payload: PushPayload, response: NotificationResponse) async {
        guard let intent = NotificationIntents.intent(for: action, payload: payload, title: response.title, text: response.text)
        else { return }
        do {
            _ = try await intent.perform()
            await apply(SilentRefresh(changed: payload.kind.refreshedList.map { [$0.rawValue] } ?? [], cleared: []))
        } catch let error as APIError {
            await postFailure(error, about: response, payload: payload)
        } catch {
            await postFailure(.transport(description: error.localizedDescription), about: response, payload: payload)
        }
    }

    private func postFailure(_ error: APIError, about response: NotificationResponse, payload: PushPayload) async {
        let content = UNMutableNotificationContent()
        content.title = NotificationCopy.failureTitle
        content.subtitle = response.title
        content.body = NotificationCopy.failureBody(error)
        content.threadIdentifier = response.threadID
        content.userInfo = ["hub": ["n": payload.notificationID, "kind": payload.kind.rawValue, "space": payload.space.rawValue]
            .merging(payload.openURL.map { ["url": $0.absoluteString] } ?? [:]) { $1 }
            .merging(payload.id.map { ["id": $0] } ?? [:]) { $1 }]
        content.filterCriteria = payload.space.rawValue
        try? await center.add(UNNotificationRequest(identifier: "failure:\(response.requestID)", content: content, trigger: nil))
    }

    /// Opens the item in the app (DESIGN §2.2: outside the scope, the scope widens); on the Mac
    /// the main window comes forward.
    private func open(_ url: URL?) async {
        #if os(macOS)
            NSApplication.shared.activate()
        #endif
        guard let model, let url else { return }
        await model.open(url)
        clearDelivered(opening: [url])
    }

    private func reveal(_ route: Route) async {
        #if os(macOS)
            NSApplication.shared.activate()
        #endif
        await model?.reveal(route)
    }

    /// "Réglages de Lineup" in the system's notification settings.
    func openSettings() {
        model?.router.open(.settings(.section(.notifications)))
    }

    // MARK: Watching

    /// Keeps the badge on the overview's counts, registers with APNs whenever the device is
    /// paired, and clears the notifications of the items that come on screen.
    private func watch(_ model: AppModel) {
        let counts = Observations { [weak model] in model?.overview.state.value?.counts }
        watchers.append(Task { [weak self] in
            for await _ in counts { await self?.updateBadge() }
        })
        let pairing = Observations { [weak model] in model?.pairing }
        watchers.append(Task { [weak self] in
            for await state in pairing {
                guard let self, let state else { return }
                if case .paired = state {
                    self.registerForRemoteNotifications()
                    await self.syncRegistration()
                } else {
                    self.isRegistered = false
                }
            }
        })
        let shown = Observations { [weak model] in model.map { Self.shownLinks(in: $0.router) } ?? [] }
        watchers.append(Task { [weak self] in
            for await links in shown { self?.clearDelivered(opening: links) }
        })
    }

    private func watchActivation() {
        guard activation == nil else { return }
        #if os(iOS)
            let name = UIApplication.didBecomeActiveNotification
        #elseif os(macOS)
            let name = NSApplication.didBecomeActiveNotification
        #endif
        activation = NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self else { return }
                Task { await self.authorizationMayHaveChanged() }
            }
        }
    }

    /// The links of what the window shows: the current tab's stack on iPhone and the Duo, the
    /// detail column on Mac, and the sheet.
    private static func shownLinks(in router: Router) -> Set<URL> {
        var routes: [Route] =
            switch router.layout {
            case .tabs: router.stack
            case .columns: (router.detail.map { [$0] } ?? []) + router.detailPath
            }
        if let sheet = router.sheet { routes.append(sheet) }
        return Set(routes.compactMap(DeepLink.url(for:)))
    }

    // MARK: Tables

    #if DEBUG
        static let environment = PushEnvironment.sandbox
    #else
        static let environment = PushEnvironment.production
    #endif

    private static let timersLink = URL(string: "hub://timers")!

    /// Where a tap lands when an Azure DevOps push could not be resolved: the list of its kind.
    private static func list(for kind: PushKind) -> Route {
        switch kind.attentionKind {
        case .review: .dev(.reviews)
        case .build: .dev(.pipelines)
        case .issue: .dev(.issues)
        default: .dev(.pullRequests)
        }
    }

    private static func refresher(for list: RefreshedList, in model: AppModel) -> @MainActor @Sendable () async -> Void {
        switch list {
        case .dev: { await model.dev.refresh() }
        case .reminders: { await model.reminders.refresh() }
        case .handoffs: { await model.handoffs.refresh() }
        case .tasks: { await model.tasks.refresh() }
        case .sessions: { await model.sessions.refresh() }
        case .guides: { await model.guides.refresh() }
        case .logs: { await model.logs.refresh() }
        case .meals: { await model.meals.refresh() }
        case .knowledge: { await model.knowledge.refresh() }
        case .features: { await model.capabilities.refresh(using: model.repository.client) }
        }
    }

    static func categories(offering offers: (HubFeature) -> Bool) -> Set<UNNotificationCategory> {
        Set(NotificationCategory.allCases.map { $0.system(actions: $0.actions(offering: offers)) })
    }
}

extension NotificationCategory {
    /// The system category with its buttons (DESIGN §11.1).
    func system(actions: [NotificationAction]) -> UNNotificationCategory {
        let actions = actions.map(\.system)
        return UNNotificationCategory(
            identifier: rawValue, actions: actions, intentIdentifiers: [],
            hiddenPreviewsBodyPlaceholder: hiddenPreviewBody, options: [])
    }
}

extension NotificationAction {
    var system: UNNotificationAction {
        var options: UNNotificationActionOptions = []
        if opensApp { options.insert(.foreground) }
        if needsUnlock { options.insert(.authenticationRequired) }
        let icon = UNNotificationActionIcon(systemImageName: systemImage)
        if let input = textInput {
            return UNTextInputNotificationAction(
                identifier: rawValue, title: title, options: options, icon: icon,
                textInputButtonTitle: input.button, textInputPlaceholder: input.placeholder)
        }
        return UNNotificationAction(identifier: rawValue, title: title, options: options, icon: icon)
    }
}
