import HubCore
import HubDesign
import SwiftUI

/// The feature registry (ARCHITECTURE §4.1): every route to the root view of the feature that
/// owns it. Each `<Name>RootView(route:)` is filled by its feature item; this switch is the
/// shell's (A7).
struct RouteView: View {
    let route: Route
    @Environment(RemindersStore.self) private var reminders
    @Environment(HubCapabilities.self) private var capabilities

    var body: some View {
        // A screen of a feature turned off on the hub, however it was reached, says so
        // (hub-api.md §2.5). Every Pro screen stands behind the Pro lock (DESIGN §9.3).
        if let missing = capabilities.missingFeature(for: route) {
            FeatureOffView(feature: missing)
        } else {
            content.proLockInStack(space: route.lockedSpace(reminderSpace: { reminders.reminder(id: $0)?.space }))
        }
    }

    @ViewBuilder private var content: some View {
        switch route {
        case .today(let route): TodayRootView(route: route)
        case .hub(let space):
            #if os(iOS)
                HubScreen(space: space)
            #else
                // The Mac lists the hubs' places in its sidebar: a hub has no screen of its own.
                EmptyState.nothingSelected
            #endif
        case .dev(let route): DevRootView(route: route)
        case .reminders(let route): RemindersRootView(route: route)
        case .handoffs(let route): HandoffsRootView(route: route)
        case .tasks(let route): TasksRootView(route: route)
        case .sessions(let route): SessionsRootView(route: route)
        case .sport(let route): SportRootView(route: route)
        case .runner(let route): RunnerRootView(route: route)
        case .recipes(let route): RecipesRootView(route: route)
        case .timers(let route): TimersRootView(route: route)
        case .meals(let route): MealsRootView(route: route)
        case .watches(let route): WatchesRootView(route: route)
        case .activity: ActivityRootView()
        case .projects(let route): ProjectsRootView(route: route)
        case .knowledge(let route): KnowledgeRootView(route: route)
        case .search(let route): SearchRootView(route: route)
        case .onboarding(let route): OnboardingRootView(route: route)
        case .settings(let route): SettingsRootView(route: route)
        case .chat(let route): ChatRootView(route: route)
        case .guide(let id): GuideRouteView(id: id)
        }
    }
}

extension Route {
    /// `.pro` for a screen that shows Pro content only: the Dev lists and items, handoffs,
    /// sessions, the Pro hub and the Pro reminders. "Tout" screens answer `nil` and redact their
    /// Pro rows instead; Savoir checks the lock itself.
    func lockedSpace(reminderSpace: (String) -> Space?) -> Space? {
        let space: Space? =
            switch self {
            case .dev, .handoffs, .sessions: .pro
            case .projects(.list(let space)), .projects(.plan(_, let space)): space
            case .hub(let space): space
            case .reminders(.list(let space)), .reminders(.new(let space)): space
            case .reminders(.detail(let id)), .reminders(.edit(let id)), .reminders(.sendToAssistant(let id)): reminderSpace(id)
            default: nil
            }
        return space == .pro ? .pro : nil
    }
}

/// `.guide(id:)` pushed as it is: the programme or the recipe its kind says, once the guides
/// are known (`AppModel.placement(ofGuide:kind:)`); a guide the server does not know, a recipe.
private struct GuideRouteView: View {
    let id: String
    @Environment(GuidesStore.self) private var guides

    var body: some View {
        if let value = guides.state.value {
            let kind = value.guides.first { $0.id == id }?.kind ?? .recipe
            RouteView(route: AppModel.placement(ofGuide: id, kind: kind).route)
        } else if guides.state.error != nil {
            RouteView(route: .recipes(.overview(guideID: id)))
        } else {
            ProgressView()
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .task { await guides.refresh() }
        }
    }
}
