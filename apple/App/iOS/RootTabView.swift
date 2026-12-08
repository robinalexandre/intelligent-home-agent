import HubCore
import HubDesign
import SwiftUI

/// The iPhone root (DESIGN §3.1, §19): six tabs, each a list with its detail through
/// `AdaptivePanes`, so the open Duo held in landscape shows both and every other pose pushes.
/// Only system containers: folded, the system moves the tab bar and the bar items into its side
/// strip by itself.
struct RootTabView: View {
    @Environment(AppModel.self) private var model
    @Environment(WorkoutEngine.self) private var workout
    @Environment(TimerEngine.self) private var timers

    var body: some View {
        @Bindable var router = model.router
        TabView(selection: $router.tab) {
            Tab(ShellCopy.tab(.today), systemImage: "tray.full", value: Router.Tab.today) {
                TabPanes(tab: .today) {
                    TodayRootView(route: .inbox)
                        .toolbar { TodayToolbar(scope: model.scope.space) }
                }
            }
            .badge(model.overview.state.value?.counts.attention ?? 0)

            Tab(ShellCopy.tab(.pro), systemImage: "chevron.left.forwardslash.chevron.right", value: Router.Tab.pro) {
                TabPanes(tab: .pro) { HubScreen(space: .pro) }
            }

            Tab(ShellCopy.tab(.perso), systemImage: "figure.run", value: Router.Tab.perso) {
                TabPanes(tab: .perso) { HubScreen(space: .perso) }
            }

            // With the chat, the assistant's tab opens on the conversation; Relances, Sentinelle
            // and Autorisations stay one tap away in its bar (DESIGN §7.13).
            if model.capabilities.offers(Place.chat) {
                Tab(model.capabilities.assistantName, systemImage: Place.chat.symbol, value: Router.Tab.assistant) {
                    TabPanes(tab: .assistant) { ChatRootView(route: .thread) }
                }
                .badge(model.chat.overview?.thread.pending ?? 0)
            } else if model.capabilities.offers(Place.assistant) {
                Tab(model.capabilities.assistantName, systemImage: Place.assistant.symbol, value: Router.Tab.assistant) {
                    TabPanes(tab: .assistant) { SettingsRootView(route: .assistantHome) }
                }
            }

            if model.capabilities.offers(Place.places) {
                Tab(ShellCopy.tab(.places), systemImage: Place.places.symbol, value: Router.Tab.places) {
                    TabPanes(tab: .places) { SettingsRootView(route: .placesHome) }
                }
            }

            Tab(value: Router.Tab.search, role: .search) {
                TabPanes(tab: .search) { SearchRootView(route: .home(query: nil)) }
            }
        }
        .tabViewBottomAccessory(isEnabled: NowBar.isLive(workout: workout, timers: timers)) {
            NowBar()
        }
        .sensoryFeedback(.selection, trigger: tabChanges)
        .onChange(of: router.tab) {
            let preferences = model.repository.stores.preferences
            Task {
                if await preferences.value.haptics { tabChanges += 1 }
            }
        }
    }

    /// Counts the tab changes that the "Haptique" setting lets through (DESIGN §13.2).
    @State private var tabChanges = 0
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
                .toolbar { MoreBackButton(link: more) }
                .background { MoreBarProbe(link: more, shown: isOnScreen) }
        } destination: { route in
            PaneRouteView(route: route)
        }
        .proLock(space: tab.space == .pro ? .pro : nil)
        // Again when the tab comes back with a screen still pushed.
        .background { MoreBarProbe(link: more, shown: isOnScreen) }
    }

    /// Chosen from "Autre", the tab tells the router it is the one on screen, so what it opens
    /// lands on its own path.
    private func isOnScreen() {
        guard router.tab != tab else { return }
        Task { @MainActor in
            if more.isUnderMore, router.tab != tab { router.tab = tab }
        }
    }

    /// Under "Autre", one bar: the tab's own, its root leading back to the list.
    @State private var more = MoreLink()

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
