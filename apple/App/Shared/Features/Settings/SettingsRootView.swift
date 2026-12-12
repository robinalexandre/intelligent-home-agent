import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Réglages (DESIGN §9.3). On iPhone a sheet of inset grouped sections: pushed one pane,
/// side by side on the Duo unfolded in landscape (§19.4). On Mac the `Settings` window with
/// the sections in a sidebar, as the system's own Settings; `.section(x)` selects `x`.
struct SettingsRootView: View {
    let route: SettingsRoute

    var body: some View {
        switch route {
        case .root:
            #if os(macOS)
            SettingsWindow(route: route)
            #else
            SettingsHome()
            #endif
        case .section(let section):
            #if os(macOS)
            SettingsWindow(route: route)
            #else
            SettingsSectionView(section: section)
            #endif
        case .pairDevice:
            PairDeviceView()
        case .outbox:
            OutboxView()
        case .places:
            PlacesSettings()
        case .followUps:
            FollowUpsSettings()
        case .sentinel:
            SentinelSettings()
        case .approvals:
            ApprovalsSettings()
        case .portrait:
            PortraitScreen()
        case .portraitFacts:
            PortraitScreen(scope: .facts)
        case .portraitGuesses:
            PortraitScreen(scope: .guesses)
        case .dreams:
            DreamsScreen()
        case .assistantCard:
            AssistantCardScreen()
        case .assistantHome:
            AssistantHome()
        case .placesHome:
            PlacesSettings(isHome: true)
        case .mailsHome:
            MailAutomationsScreen()
        case .mailSend:
            MailSendSettings()
        case .repos:
            FollowedReposScreen()
        }
    }
}

/// One section's form, the same on both platforms.
struct SettingsSectionView: View {
    let section: SettingsRoute.Section

    var body: some View {
        Group {
            switch section {
            case .spaces: SpacesSettings()
            case .features: FeaturesSettings()
            case .accounts: AccountsSettings()
            case .notifications: NotificationSettings()
            case .workout: WorkoutSettings()
            case .meals: MealsSettings()
            case .health:
                #if os(iOS)
                HealthSettings()
                #else
                EmptyView()
                #endif
            case .sessions: SessionsSettings()
            case .assistant: AssistantSettings()
            case .security: SecuritySettings()
            case .devices: DevicesSettings()
            case .data: DataSettings()
            case .appearance: AppearanceSettings()
            case .updates: UpdatesSettings()
            case .about: AboutSettings()
            }
        }
        .settingsForm()
        .navigationTitle(SettingsCopy.title(section))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
    }
}

/// Loads what the root's values need, once Réglages opens.
private struct SettingsLoader: ViewModifier {
    @Environment(AppModel.self) private var model
    @Environment(SettingsStore.self) private var settings
    @Environment(DevicesStore.self) private var devices

    func body(content: Content) -> some View {
        content.task {
            await SettingsDemo.prepare(model: model, settings: settings)
            settings.connect(model.notifications)
            await reload()
        }
    }

    private func reload() async {
        async let local: Void = settings.refreshLocal()
        async let server: Void = settings.refresh()
        async let list: Void = devices.refresh()
        async let overview: Void = settings.refreshOverview()
        _ = await (local, server, list, overview)
    }
}

#if os(iOS)
/// The iPhone root: who this device is, then the sections in four groups, each row with the
/// value it holds. The section opens beside the list when the system gives two panes.
struct SettingsHome: View {
    @Environment(AppModel.self) private var model
    @Environment(SettingsStore.self) private var settings
    @Environment(DevicesStore.self) private var devices
    @Environment(AppLock.self) private var lock
    @Environment(Router.self) private var router
    @State private var selection: SettingsRoute?

    private var health: HealthSync { model.health }

    var body: some View {
        if SettingsDemo.showsLockCover(model: model) {
            NavigationStack {
                Color.clear.proLock(space: .pro)
            }
            .modifier(SettingsLoader())
        } else {
            panes
        }
    }

    private var panes: some View {
        AdaptivePanes(selection: $selection) {
            list
                .background { SettingsSplitDefault(selection: $selection) }
        } detail: { route in
            SettingsRootView(route: route)
                .navigationDestination(for: SettingsRoute.self) { SettingsRootView(route: $0) }
        }
        .modifier(SettingsLoader())
        .task {
            if selection == nil { selection = SettingsDemo.openedRoute(model: model) }
        }
    }

    private var list: some View {
        List {
            Section {
                SettingsIdentityHeader()
            }
            if model.mode.isDemo {
                LeaveDemoSection()
            }
            ForEach(
                Array(SettingsRoute.Section.groups(offered: model.capabilities, health: HealthSync.offers(model)).enumerated()),
                id: \.offset
            ) { _, group in
                Section {
                    ForEach(group, id: \.self) { section in
                        PaneLink(value: SettingsRoute.section(section)) {
                            SettingsTileLabel(
                                title: SettingsCopy.title(section), section: section,
                                value: summary(section), valueTone: summaryTone(section))
                        }
                    }
                }
            }
        }
        .navigationTitle(SettingsCopy.title)
        .toolbar {
            if case .settings = router.sheet {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.close, systemImage: "xmark") { router.dismiss() }
                }
            }
        }
        .refreshable {
            async let local: Void = settings.refreshLocal()
            async let server: Void = settings.refresh()
            async let list: Void = devices.refresh()
            async let overview: Void = settings.refreshOverview()
            _ = await (local, server, list, overview)
        }
    }

    private func summary(_ section: SettingsRoute.Section) -> String? {
        switch section {
        case .spaces: SettingsCopy.launchScope(settings.device.launchScope)
        case .notifications:
            SettingsCopy.string(
                "settings.home.notifications \(PushCategory.allCases.filter(settings.preferences.isOn).count) \(PushCategory.allCases.count)")
        case .appearance: SettingsCopy.appearance(settings.preferences.appearance)
        case .security:
            lock.isEnabled ? SettingsCopy.biometryName(lock.biometry) : SettingsCopy.string("settings.home.off")
        case .devices: devices.state.value.map { _ in "\(devices.apps.count)" }
        case .data:
            if settings.failedCount > 0 {
                SettingsCopy.string("settings.home.data.failed \(settings.failedCount)")
            } else if settings.pendingCount > 0 {
                SettingsCopy.string("settings.home.data.pending \(settings.pendingCount)")
            } else {
                settings.cacheBytes.map(SettingsCopy.bytes)
            }
        case .updates:
            model.serverUpdates.updates?.canInstall == true
                ? model.serverUpdates.updates?.latest.map { SettingsCopy.string("settings.updates.available \($0.version)") }
                : nil
        case .about: SettingsAppInfo.shortVersion
        case .health:
            health.enabled.isEmpty
                ? nil : HealthCopy.string("health.home.count \(health.enabled.count) \(HealthDataType.allCases.count)")
        case .workout, .meals, .sessions, .assistant, .features, .accounts: nil
        }
    }

    private func summaryTone(_ section: SettingsRoute.Section) -> Color {
        if section == .data, settings.failedCount + settings.pendingCount > 0 { return .hub.statusPendingText }
        return .secondary
    }
}

/// Side by side, the detail pane shows the first section rather than an empty pane, as the
/// system's Settings does; one pane, nothing is pushed by itself.
private struct SettingsSplitDefault: View {
    @Binding var selection: SettingsRoute?
    @Environment(\.paneContext) private var context

    var body: some View {
        Color.clear
            .onChange(of: context.isSplit, initial: true) { _, isSplit in
                if isSplit, selection == nil { selection = .section(.spaces) }
            }
    }
}
#endif

#if os(macOS)
/// The Mac's `Settings` window: the sections in a sidebar, as the system's own Settings, and
/// the selected one's grouped form. Eleven sections do not fit a tab bar at a settings window's
/// width, so the sidebar stands in for the tabs of DESIGN §3.3.
struct SettingsWindow: View {
    let route: SettingsRoute
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var selection: SettingsRoute.Section

    init(route: SettingsRoute) {
        self.route = route
        _selection = State(initialValue: Self.section(of: route) ?? .spaces)
    }

    var body: some View {
        // A fixed sidebar rather than a split view: the window is not meant to hide it, and its
        // width must fit "Journal alimentaire" whatever width the window restores.
        HStack(spacing: 0) {
            List(selection: Binding($selection)) {
                ForEach(Array(SettingsRoute.Section.groups(offered: model.capabilities).enumerated()), id: \.offset) { _, group in
                    Section {
                        ForEach(group, id: \.self) { section in
                            Label {
                                Text(SettingsCopy.title(section))
                            } icon: {
                                SettingsIcon(section, side: 20)
                            }
                            .tag(section)
                        }
                    }
                }
            }
            .listStyle(.sidebar)
            .frame(width: 232)
            Divider()
            NavigationStack {
                SettingsSectionView(section: selection)
                    .navigationDestination(for: SettingsRoute.self) { SettingsRootView(route: $0) }
            }
            .id(selection)
        }
        .frame(minWidth: 760, idealWidth: 820, minHeight: 520, idealHeight: 640)
        .environment(\.closeSettings, CloseSettingsAction { dismiss() })
        .modifier(SettingsLoader())
        .onChange(of: route) { _, route in
            if let section = Self.section(of: route) { selection = section }
        }
    }

    private static func section(of route: SettingsRoute) -> SettingsRoute.Section? {
        switch route {
        case .section(let section): section
        case .pairDevice: .devices
        case .outbox: .data
        case .places, .placesHome: .devices
        case .repos: .features
        case .followUps, .sentinel, .approvals, .portrait, .portraitFacts, .portraitGuesses, .dreams, .assistantCard, .assistantHome,
            .mailsHome, .mailSend:
            .assistant
        case .root: nil
        }
    }
}
#endif

/// Closes Réglages: the sheet on iPhone (through the router), the Settings window on Mac.
struct CloseSettingsAction {
    let perform: @MainActor () -> Void

    @MainActor func callAsFunction() { perform() }
}

extension EnvironmentValues {
    @Entry var closeSettings: CloseSettingsAction?
}

/// The first group of the root: the app, this device and where it is paired.
struct SettingsIdentityHeader: View {
    @Environment(AppModel.self) private var model
    @Environment(DevicesStore.self) private var devices
    @ScaledMetric(relativeTo: .title) private var tile: CGFloat = 56

    var body: some View {
        HStack(spacing: Spacing.l) {
            LineupMark(style: .tile)
                .frame(width: tile, height: tile)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(devices.me?.name ?? SettingsAppInfo.deviceModel)
                    .font(.hub.cardTitle)
                // The dot is a glyph so it sits on the first line's baseline when the text wraps.
                HStack(alignment: .firstTextBaseline, spacing: Spacing.xs) {
                    Text(Image(systemName: "circle.fill"))
                        .font(.system(size: HubSize.dot))
                        .foregroundStyle(status.color)
                        .accessibilityHidden(true)
                    Text(status.text)
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if unencrypted {
                    Chip(
                        SettingsCopy.string("settings.home.unencrypted"), symbol: "lock.open.fill",
                        tone: .status(.attention), size: .small
                    )
                    .accessibilityHint(SettingsCopy.string("settings.home.unencrypted.detail"))
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, Spacing.xs)
        .accessibilityElement(children: .combine)
    }

    /// Paired with a home server reached in plain HTTP (docs/install.md): said where the server is.
    private var unencrypted: Bool {
        guard case .paired(let host) = model.pairing, !model.mode.isMock else { return false }
        return HubClient.Configuration(host: host)?.isEncrypted == false
    }

    private var status: (text: String, color: Color) {
        switch model.pairing {
        case .paired(let host):
            model.mode.isMock
                ? (SettingsCopy.string("settings.home.demo"), .hub.statusPending)
                : (SettingsCopy.string("settings.home.paired \(host)"), .hub.statusOk)
        case .revoked: (CommonCopy.string("banner.unpaired"), .hub.statusAttention)
        case .unpaired: (SettingsCopy.string("settings.home.unpaired"), .secondary)
        }
    }
}

#Preview("Réglages") {
    SettingsRootView(route: .root)
        .previewEnvironment()
}

#Preview("Réglages, sombre") {
    SettingsRootView(route: .root)
        .previewEnvironment()
        .preferredColorScheme(.dark)
}
