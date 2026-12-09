import HubCore
import HubDesign
import SwiftUI

/// Every entry of the two hubs (DESIGN §6.1, §7.1) and of the Mac sidebar (§3.3). The hubs and
/// the sidebar list the same places, so a row and its sidebar item never disagree.
enum Place: String, Hashable, Sendable, CaseIterable {
    case today
    /// The chat with the assistant: the root of the assistant's tab on iPhone, a sidebar item
    /// on Mac.
    case chat
    case knowledge
    case pullRequests
    case reviews
    case pipelines
    case issues
    case proReminders
    case handoffs
    case sessions
    case sport
    case meals
    /// Goals and this week at a glance (hub-api.md §30): a row of the Perso hub below Journal
    /// alimentaire, and an item of the Perso group on Mac.
    case activity
    case recipes
    case guides
    case persoReminders
    case tasks
    /// What the assistant knows of the user and does by herself (Portrait, Rêves, Relances,
    /// Sentinelle, Autorisations): an iPhone tab, a Mac sidebar item.
    case assistant
    /// The position this iPhone shares and the places it watches: a row of the Perso hub on
    /// iPhone, a Mac sidebar item.
    case places
    /// What the assistant does to the user's mail by itself (the rules, the offers, the last 30
    /// days of activity): a row of the Perso hub on iPhone, above Lieux; an item of the Perso
    /// group on Mac.
    case mails
    /// Veilles: searches and prices followed across sites (hub-api.md §26); a row of the Perso hub
    /// on iPhone, above Mails, and an item of the Perso group on Mac.
    case watches
    /// The accounts and repositories the dev activity follows: the last row of the Pro hub on
    /// iPhone, the last item of the Pro group on Mac, only on a hub that has them (API level 4).
    case repos
    /// Mac sidebar foot, only while a timer runs.
    case timers

    static let proHub: [Place] = [.pullRequests, .reviews, .pipelines, .issues, .proReminders, .handoffs, .sessions, .knowledge, .repos]
    static let persoHub: [Place] = [.sport, .meals, .activity, .recipes, .guides, .persoReminders, .tasks, .knowledge, .watches, .mails, .places]
    static let proSidebar: [Place] = [.pullRequests, .reviews, .pipelines, .issues, .proReminders, .handoffs, .sessions, .repos]
    static let persoSidebar: [Place] = [.sport, .meals, .activity, .recipes, .guides, .persoReminders, .tasks, .watches, .mails]

    static func hub(_ space: Space) -> [Place] { space == .pro ? proHub : persoHub }

    var title: String {
        self == .assistant ? HubCapabilities.savedAssistantName : ShellCopy.string("shell.place.\(rawValue)")
    }

    /// What the row says when there is nothing to count yet, or the source failed.
    var fallback: String { ShellCopy.string("shell.place.\(rawValue).about") }

    var symbol: String {
        switch self {
        case .today: "tray.full"
        case .chat: "bubble.left.and.text.bubble.right"
        case .knowledge: "point.3.connected.trianglepath.dotted"
        case .pullRequests: "arrow.triangle.pull"
        case .reviews: "eye"
        case .pipelines: "bolt.horizontal"
        case .issues: "smallcircle.filled.circle"
        case .proReminders, .persoReminders: "bell"
        case .handoffs: "arrow.left.arrow.right"
        case .sessions: "text.bubble"
        case .sport: "figure.strengthtraining.traditional"
        case .meals: "fork.knife"
        case .activity: "figure.walk"
        case .recipes: "frying.pan"
        case .guides: "list.bullet.clipboard"
        case .tasks: "sparkles"
        case .assistant: "sparkles"
        case .places: "mappin.and.ellipse"
        case .mails: "envelope"
        case .watches: "binoculars"
        case .repos: "folder.badge.gearshape"
        case .timers: "timer"
        }
    }

    /// Domain colours tint symbols only (DESIGN §12.1); Pro places keep the app tint.
    var tint: Color {
        switch self {
        case .sport, .activity: .hub.domainSport
        case .meals: .hub.domainMeals
        case .recipes: .hub.domainRecipes
        case .guides: .hub.domainGuides
        case .proReminders, .persoReminders: .hub.domainReminders
        case .handoffs: .hub.domainHandoffs
        case .tasks, .assistant, .chat: .hub.assistantText
        case .timers: .hub.timerAlarm
        default: .hub.tint
        }
    }

    /// The space a place belongs to; `nil` for the cross-space ones.
    var space: Space? {
        switch self {
        case .today, .chat, .knowledge, .assistant, .places, .mails, .timers: nil
        case .pullRequests, .reviews, .pipelines, .issues, .proReminders, .handoffs, .sessions, .repos: .pro
        case .sport, .meals, .activity, .recipes, .guides, .persoReminders, .tasks, .watches: .perso
        }
    }

    /// The iPhone hub whose list holds the place: its space, and Perso for Lieux and Mails.
    var phoneHub: Space? {
        self == .places || self == .mails ? .perso : space
    }

    /// The route the place opens. Savoir takes the space filter of the hub it was opened from.
    func route(from hub: Space? = nil) -> Route {
        switch self {
        case .today: .today(.inbox)
        case .chat: .chat(.threads)
        case .knowledge: .knowledge(.home(space: hub))
        case .pullRequests: .dev(.pullRequests)
        case .reviews: .dev(.reviews)
        case .pipelines: .dev(.pipelines)
        case .issues: .dev(.issues)
        case .proReminders: .reminders(.list(space: .pro))
        case .persoReminders: .reminders(.list(space: .perso))
        case .handoffs: .handoffs(.list)
        case .sessions: .sessions(.list)
        case .sport: .sport(.home)
        case .meals: .meals(.day(nil))
        case .activity: .activity
        case .recipes: .recipes(.list(kind: .recipe))
        case .guides: .recipes(.list(kind: .guide))
        case .tasks: .tasks(.list)
        case .assistant: .settings(.assistantHome)
        case .places: .settings(.placesHome)
        case .mails: .settings(.mailsHome)
        case .watches: .watches(.list)
        case .repos: .dev(.repos(nil))
        case .timers: .timers(.board)
        }
    }

    /// The place whose list holds `route`, so a deep link lands under the right sidebar item
    /// and on the right hub row, with Back leading to that list.
    static func parent(of route: Route) -> Place? {
        switch route {
        case .today: .today
        case .hub: nil
        case .dev(let dev):
            switch dev {
            case .pullRequests, .pullRequest, .checkSteps, .ackPullRequest, .snoozePullRequest, .park, .delegate: .pullRequests
            case .reviews, .review: .reviews
            case .pipelines, .run, .ackRun: .pipelines
            case .issues, .issue: .issues
            case .repos: .repos
            }
        case .reminders(.list(let space)), .reminders(.new(let space)): space == .perso ? .persoReminders : .proReminders
        case .reminders: nil
        case .handoffs: .handoffs
        case .tasks: .tasks
        case .sessions: .sessions
        case .sport, .runner: .sport
        case .recipes(.list(let kind)): kind == .guide ? .guides : .recipes
        case .recipes, .guide: .recipes
        case .timers: .timers
        case .meals: .meals
        case .activity: .activity
        case .knowledge: .knowledge
        case .settings(.assistantHome), .settings(.followUps), .settings(.sentinel), .settings(.approvals),
            .settings(.portrait), .settings(.portraitFacts), .settings(.portraitGuesses), .settings(.dreams), .settings(.assistantCard),
            .settings(.mailSend):
            .assistant
        case .settings(.placesHome), .settings(.places): .places
        case .settings(.mailsHome): .mails
        case .watches: .watches
        case .settings(.repos): .repos
        case .chat: .chat
        case .search, .onboarding, .settings: nil
        }
    }
}
