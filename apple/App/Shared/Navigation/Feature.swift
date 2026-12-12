import Foundation

/// One per feature folder (ARCHITECTURE §2): the name and symbol the shell shows before the
/// feature exists, and the route its root view opens on.
enum Feature: String, CaseIterable, Hashable, Sendable {
    case today
    case dev
    case reminders
    case handoffs
    case tasks
    case sessions
    case sport
    case runner
    case recipes
    case timers
    case meals
    case knowledge
    case chat
    case search
    case onboarding
    case settings

    var title: String { ShellCopy.string("shell.feature.\(rawValue)") }

    var symbol: String {
        switch self {
        case .today: "tray.full"
        case .dev: "arrow.triangle.pull"
        case .reminders: "bell"
        case .handoffs: "arrow.left.arrow.right"
        case .tasks: "sparkles"
        case .sessions: "text.bubble"
        case .sport: "figure.strengthtraining.traditional"
        case .runner: "figure.run"
        case .recipes: "frying.pan"
        case .timers: "timer"
        case .meals: "fork.knife"
        case .knowledge: "point.3.connected.trianglepath.dotted"
        case .chat: Place.chat.symbol
        case .search: "magnifyingglass"
        case .onboarding: "hand.wave"
        case .settings: "gearshape"
        }
    }

    /// Where `-HubFeature <name>` opens, and what the placeholder shell lists.
    var rootRoute: Route {
        switch self {
        case .today: .today(.inbox)
        case .dev: .dev(.pullRequests)
        case .reminders: .reminders(.list(space: nil))
        case .handoffs: .handoffs(.list)
        case .tasks: .tasks(.list)
        case .sessions: .sessions(.list)
        case .sport: .sport(.home)
        case .runner: .runner(.workout(guideID: "", session: 0))
        case .recipes: .recipes(.list(kind: .recipe))
        case .timers: .timers(.board)
        case .meals: .meals(.day(nil))
        case .knowledge: .knowledge(.home(space: nil))
        case .chat: .chat(.thread)
        case .search: .search(.home(query: nil))
        case .onboarding: .onboarding(.welcome)
        case .settings: .settings(.root)
        }
    }
}

extension Route {
    var feature: Feature? {
        switch self {
        case .today: .today
        case .hub, .guide, .watches, .activity, .projects: nil
        case .dev: .dev
        case .reminders: .reminders
        case .handoffs: .handoffs
        case .tasks: .tasks
        case .sessions: .sessions
        case .sport: .sport
        case .runner: .runner
        case .recipes: .recipes
        case .timers: .timers
        case .meals: .meals
        case .knowledge: .knowledge
        case .chat: .chat
        case .search: .search
        case .onboarding: .onboarding
        case .settings: .settings
        }
    }
}
