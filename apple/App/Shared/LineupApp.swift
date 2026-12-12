import HubDesign
#if DEBUG
import HubDesignGallery
#endif
import SwiftUI

/// The app's scenes: the tab view on iPhone, the split view on Mac, plus on Mac the Settings
/// scene, the window of a runner or stepper, the menu bar extra and the menus.
/// In Debug builds `-GallerySection <name>`, `-GalleryAnchor <group>`, `-GalleryScope perso`
/// and `-GalleryDemo panes|panes-pushed|inspector|toast` open the component gallery instead
/// (ARCHITECTURE §9.2). The indigo tint is set on every scene's root as well as the asset
/// catalog's AccentColor, so what the system draws (alerts, dialogs, menus) is never the
/// default blue.
@main
struct LineupApp: App {
    @State private var session: AppSession
    #if os(iOS)
        @UIApplicationDelegateAdaptor private var delegate: LineupAppDelegate
    #else
        @NSApplicationDelegateAdaptor private var notificationsDelegate: NotificationsAppDelegate
    #endif

    init() {
        let session = AppSession()
        _session = State(initialValue: session)
        // iOS crashes the app if a background task handler is registered once launch is over.
        session.model.backgroundRefresh.attach(session.model)
        session.model.backgroundRefresh.register()
        // Before any window: a silent push or a notification button can launch the app in the
        // background. A pairing in live mode replaces the model, whose notifications take over.
        Task {
            weak var previous: AppModel?
            for await model in Observations({ session.model }) where model !== previous {
                previous?.notifications.stop()
                previous?.location.stop()
                #if os(iOS)
                    previous?.health.stop()
                #endif
                previous = model
                Task { await model.notifications.start(model: model) }
                model.location.start(model: model)
                #if os(iOS)
                    model.health.start(model: model)
                #endif
            }
        }
    }

    var body: some Scene {
        let model = session.model
        #if os(iOS)
            WindowGroup {
                root(model)
                    .id(ObjectIdentifier(model))
            }
        #else
            // One main window: the router holds one place, so a second window would mirror it.
            Window(ShellCopy.appName, id: "main") {
                root(model)
                    .id(ObjectIdentifier(model))
            }
            .defaultSize(width: 1280, height: 800)
            .windowToolbarStyle(.unified)
            .commands { LineupCommands(model: model) }

            Window(ShellCopy.appName, id: CoverWindow.id) {
                CoverWindow()
                    .lineupEnvironment(model)
                    .tint(Color.hub.tint)
            }
            .defaultSize(width: 480, height: 720)
            .windowResizability(.contentMinSize)

            Settings {
                SettingsRootView(route: .root)
                    .lineupEnvironment(model)
                    .tint(Color.hub.tint)
            }
            LineupMenuBarExtra(model: model)
        #endif
    }

    @ViewBuilder private func root(_ model: AppModel) -> some View {
        #if DEBUG
            if ProcessInfo.processInfo.arguments.contains(where: { $0.hasPrefix("-Gallery") }) {
                ComponentGallery(options: .launchArguments())
            } else if let page = LiveActivityBoard.requested() {
                LiveActivityBoard(page: page)
            } else {
                shell(model)
            }
        #else
            shell(model)
        #endif
    }

    private func shell(_ model: AppModel) -> some View {
        ShellRoot()
            .lineupEnvironment(model)
    }
}

/// The root of a window: the platform's navigation, the router's presentations, links opened
/// from outside, the Home Screen quick actions, and the loads at launch and on activation.
struct ShellRoot: View {
    @Environment(AppModel.self) private var model
    @Environment(\.scenePhase) private var scenePhase
    #if os(iOS)
        private let quickActions = QuickActions.shared
    #endif

    var body: some View {
        Group {
            #if os(iOS)
                RootTabView()
            #else
                RootSplitView()
            #endif
        }
        .shellPresentations()
        .serverUpdateOffer()
        .inAppLinks()
        .undoToast(model.toasts)
        .tint(Color.hub.tint)
        .onOpenURL { url in Task { await model.open(url) } }
        // A universal link (https://<LINEUP_LINK_HOST>/lineup/…) tapped in Messages, WhatsApp, Safari.
        .onContinueUserActivity(NSUserActivityTypeBrowsingWeb) { activity in
            guard let url = activity.webpageURL else { return }
            Task { await model.open(url) }
        }
        .task { await model.start() }
        .onChange(of: scenePhase) { _, phase in
            guard phase == .active, !model.pairing.needsPairing else { return }
            Task { await model.refreshHub(nil, ifOlderThan: AppModel.freshFor) }
            // A feature may have been turned off or on from another device (hub-api.md §2.5).
            Task {
                await model.capabilities.refresh(using: model.repository.client)
                await model.serverUpdates.foregroundCheck()
            }
        }
        // What came from outside during onboarding opens once it closes.
        .onChange(of: isOnboarding) { _, onboarding in
            guard !onboarding else { return }
            Task { await model.releaseHeldRoute() }
            #if os(iOS)
                performQuickAction()
            #endif
        }
        // A pairing link that came during a workout or a recipe shows once that cover closes.
        .onChange(of: holdsScreen) { _, holds in
            guard !holds else { return }
            model.releaseHeldPairing()
        }
        #if os(iOS)
            .onChange(of: quickActions.pending, initial: true) { performQuickAction() }
        #endif
    }

    private var isOnboarding: Bool { model.router.cover?.isOnboarding == true }

    private var holdsScreen: Bool {
        guard let cover = model.router.cover else { return false }
        return cover.keepsCover && !cover.isOnboarding
    }

    #if os(iOS)
        private func performQuickAction() {
            guard !isOnboarding, let entry = quickActions.pending else { return }
            quickActions.pending = nil
            model.compose(entry, in: nil)
        }
    #endif
}
