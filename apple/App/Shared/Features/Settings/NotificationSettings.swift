import HubCore
import HubDesign
import SwiftUI
import UserNotifications

/// Notifications: one switch per kind of DESIGN §11.1, the Azure DevOps titles, the badge. The
/// switches are this device's: they travel with its push registration, which is asked again
/// after each change (`SettingsStore.pushSync`).
struct NotificationSettings: View {
    @Environment(AppModel.self) private var model
    @Environment(SettingsStore.self) private var settings
    @Environment(DevicesStore.self) private var devices
    @Environment(AppLock.self) private var lock
    @Environment(\.openURL) private var openURL
    @Environment(\.scenePhase) private var scenePhase
    @State private var authorization: UNAuthorizationStatus?

    private static let proAll: [PushCategory] = [
        .prAttention, .prComment, .prReady, .prFinal, .reviewRequested, .runFailed, .deployWaiting, .issueUpdated,
        .handoffNew, .handoffNeedsYou, .handoffDone,
    ]
    private static let everydayAll: [PushCategory] = [.chatReply, .chatProposal, .reminderDue, .mealEstimated]
    @Environment(HubCapabilities.self) private var capabilities

    /// The deployments' switch only while the hub lists them.
    private var pro: [PushCategory] {
        Self.proAll.filter { $0 != .deployWaiting || capabilities.reviewsDeployments }
    }

    /// The chat's switches only while the hub serves the chat.
    private var everyday: [PushCategory] {
        Self.everydayAll.filter { capabilities.offers(HubFeature.chat) || ($0 != .chatReply && $0 != .chatProposal) }
    }

    var body: some View {
        Form {
            if let notice {
                Section { notice }
            }

            Section {
                ForEach(pro, id: \.self) { category in
                    toggle(category)
                }
            } header: {
                Label(CommonCopy.string("scope.pro"), systemImage: "briefcase.fill")
            }

            Section {
                ForEach(everyday, id: \.self) { category in
                    toggle(category)
                }
            } header: {
                Text(SettingsCopy.string("settings.notifications.everyday"))
            } footer: {
                SettingsFooter(SettingsCopy.string("settings.notifications.everyday.footer"))
            }

            Section {
                Toggle(isOn: workBinding) {
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        Text(SettingsCopy.string("settings.notifications.work"))
                        Text(SettingsCopy.string("settings.notifications.work.detail"))
                            .font(.hub.footnote)
                            .foregroundStyle(.secondary)
                    }
                }
            } footer: {
                SettingsFooter(SettingsCopy.string("settings.notifications.work.footer"))
            }

            Section {
                Picker(SettingsCopy.string("settings.notifications.badge"), selection: settings.preference(\.badge)) {
                    ForEach(BadgeCount.allCases, id: \.self) { value in
                        Text(SettingsCopy.badge(value)).tag(value)
                    }
                }
                .settingsChoiceStyle()
            } header: {
                SettingsMacHidden(SettingsCopy.string("settings.notifications.badge"))
            } footer: {
                SettingsFooter(SettingsCopy.string("settings.notifications.badge.footer"))
            }
        }
        .task {
            settings.connect(model.notifications)
            await readAuthorization()
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { Task { await readAuthorization() } }
        }
    }

    private func toggle(_ category: PushCategory) -> some View {
        Toggle(isOn: settings.category(category)) {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(SettingsCopy.category(category))
                Text(SettingsCopy.detail(category))
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
            }
        }
    }

    /// Showing Azure DevOps titles moves Azure DevOps out of the locked space: asked for the owner first.
    private var workBinding: Binding<Bool> {
        let binding = settings.preference(\.hideWorkTitles)
        return Binding {
            binding.wrappedValue
        } set: { value in
            Task {
                guard await lock.unlock() else { return }
                binding.wrappedValue = value
            }
        }
    }

    private var notice: SettingsNotice? {
        switch authorization {
        case .denied?:
            return SettingsNotice(
                symbol: "bell.slash.fill", tone: .hub.statusAttention, text: SettingsCopy.string("settings.notifications.denied"),
                action: (SettingsCopy.string("settings.notifications.open_system"), { if let url = SettingsLinks.notifications { openURL(url) } }))
        case .notDetermined?:
            return SettingsNotice(
                symbol: "bell.badge", tone: .hub.tint, text: SettingsCopy.string("settings.notifications.not_asked"),
                action: (SettingsCopy.string("settings.notifications.allow"), { Task { await askAuthorization() } }))
        case nil:
            return nil
        default:
            let registered = SettingsDemo.has(.unregistered, model: model) ? false : devices.me?.push.registered
            guard registered == false else { return nil }
            return SettingsNotice(
                symbol: "antenna.radiowaves.left.and.right.slash", tone: .hub.statusPending,
                text: SettingsCopy.string("settings.notifications.not_registered"),
                action: (SettingsCopy.string("settings.notifications.register"), { model.notifications.registerForRemoteNotifications() }))
        }
    }

    private func readAuthorization() async {
        if let demo = SettingsDemo.authorization(model: model) {
            authorization = demo
            return
        }
        authorization = await UNUserNotificationCenter.current().notificationSettings().authorizationStatus
    }

    /// The system's question through `Notifications`, then the registration that brings the
    /// device token and `PUT /devices/me/push`.
    private func askAuthorization() async {
        if await model.notifications.requestAuthorization() {
            model.notifications.registerForRemoteNotifications()
        }
        await readAuthorization()
    }
}

/// A group header shown on iPhone only: on Mac the control's own label already says it.
struct SettingsMacHidden: View {
    let text: String

    init(_ text: String) {
        self.text = text
    }

    var body: some View {
        #if os(iOS)
        Text(text)
        #endif
    }
}

#Preview {
    NavigationStack { SettingsRootView(route: .section(.notifications)) }
        .previewEnvironment()
}
