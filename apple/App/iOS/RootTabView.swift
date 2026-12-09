import HubCore
import HubDesign
import SwiftUI

/// The iPhone root (DESIGN §3.1, §19): at most five tabs (`Router.Tab.shown`), so the system
/// never folds one under its own "Autre", each a list with its detail through `AdaptivePanes`,
/// so the open Duo held in landscape shows both and every other pose pushes. Only system
/// containers: folded, the system moves the tab bar and the bar items into its side strip by
/// itself.
struct RootTabView: View {
    @Environment(AppModel.self) private var model
    @Environment(WorkoutEngine.self) private var workout
    @Environment(TimerEngine.self) private var timers

    var body: some View {
        @Bindable var router = model.router
        let shown = Router.Tab.shown(by: model.capabilities)
        TabView(selection: $router.tab) {
            Tab(ShellCopy.tab(.today), systemImage: "tray.full", value: Router.Tab.today) {
                TabPanes(tab: .today) {
                    TodayRootView(route: .inbox)
                        .toolbar { TodayToolbar(scope: model.scope.space) }
                }
            }
            .badge(model.overview.state.value?.counts.attention ?? 0)

            // With the chat, the assistant's tab opens on the conversation, its screens on its
            // card (DESIGN §7.13).
            if shown.contains(.assistant) {
                if model.capabilities.offers(Place.chat) {
                    Tab(model.capabilities.assistantName, systemImage: Place.chat.symbol, value: Router.Tab.assistant) {
                        TabPanes(tab: .assistant) { ChatRootView(route: .thread) }
                    }
                    .badge(model.chat.overview?.thread.pending ?? 0)
                } else {
                    Tab(model.capabilities.assistantName, systemImage: Place.assistant.symbol, value: Router.Tab.assistant) {
                        TabPanes(tab: .assistant) { SettingsRootView(route: .assistantHome) }
                    }
                }
            }

            if shown.contains(.pro) {
                Tab(ShellCopy.tab(.pro), systemImage: "chevron.left.forwardslash.chevron.right", value: Router.Tab.pro) {
                    TabPanes(tab: .pro) { HubScreen(space: .pro) }
                }
            }

            if shown.contains(.perso) {
                Tab(ShellCopy.tab(.perso), systemImage: "house", value: Router.Tab.perso) {
                    TabPanes(tab: .perso) { HubScreen(space: .perso) }
                }
            }

            Tab(value: Router.Tab.search, role: .search) {
                TabPanes(tab: .search) { SearchRootView(route: .home(query: nil)) }
            }
        }
        .modifier(PadSidebar())
        .tabViewBottomAccessory(isEnabled: NowBar.isLive(workout: workout, timers: timers)) {
            NowBar()
        }
        .sensoryFeedback(.selection, trigger: tabChanges)
        .onChange(of: router.tab) {
            router.leave(hidden: model.capabilities.hiddenSpaces)
            let preferences = model.repository.stores.preferences
            Task {
                if await preferences.value.haptics { tabChanges += 1 }
            }
        }
        .onChange(of: model.capabilities.hiddenSpaces, initial: true) { _, hidden in
            router.leave(hidden: hidden)
        }
    }

    /// Counts the tab changes that the "Haptique" setting lets through (DESIGN §13.2).
    @State private var tabChanges = 0
}

/// The iPad, like the Mac, keeps its places in a sidebar and shows one area beside it (DESIGN
/// §3.3): the same tabs, as a system sidebar the person can still fold into a tab bar. Decided
/// by the device, not the size: the iPhone, the Duo included, keeps its tab bar in every pose.
private struct PadSidebar: ViewModifier {
    func body(content: Content) -> some View {
        if UIDevice.current.userInterfaceIdiom == .pad {
            content
                .tabViewStyle(.sidebarAdaptable)
                .defaultAdaptableTabBarPlacement(.sidebar)
        } else {
            content
        }
    }
}

/// One tab: its root and the path of what it opened, held by the router (DESIGN §19.5). The
/// list pane shows the deepest list (the hub, then the section's list with Back to the hub),
/// the detail pane the item (ARCHITECTURE §4.1).
private struct TabPanes<Root: View>: View {
    let tab: Router.Tab
    @ViewBuilder let root: Root
    @Environment(Router.self) private var router

    var body: some View {
        AdaptivePanes(path: router.stack(for: tab), isList: \.isList, companion: Self.companion) {
            root
                .unpairedBanner()
        } destination: { route in
            PaneRouteView(route: route)
        }
        .proLock(space: tab.space == .pro ? .pro : nil)
    }

    /// Savoir in the list pane: the groups, or the fiche of the selected node, beside it
    /// (DESIGN §7.12.3), instead of an empty pane.
    private static func companion(_ list: Route?) -> AnyView? {
        guard case .knowledge(.home) = list else { return nil }
        return AnyView(KnowledgeCompanionPane())
    }
}

/// A route of a tab's path, told whether it sits in the detail pane.
private struct PaneRouteView: View {
    let route: Route
    @Environment(\.paneContext) private var pane

    var body: some View {
        RouteView(route: route)
            .environment(\.shellColumn, pane.isDetailPane ? .detail : .single)
            .inAppLinks(pane.isDetailPane ? .detail : .list)
            .unpairedBanner(isShown: !pane.isDetailPane)
    }
}

/// Aujourd'hui's bar (DESIGN §3.1): the compose menu, then Réglages, in one group so the folded
/// strip lists the primary action first (§19.2 rule 3, §19.4).
private struct TodayToolbar: ToolbarContent {
    let scope: Space?

    var body: some ToolbarContent {
        ToolbarItemGroup(placement: .primaryAction) {
            ComposeMenu(space: scope)
            SettingsButton()
        }
    }
}

#Preview("Tabs") {
    RootTabView()
        .shellPresentations()
        .previewEnvironment()
}
