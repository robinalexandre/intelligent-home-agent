import Foundation
import HubAPI
import HubCore
import HubIntents
import Observation

/// What the paired hub says about itself (`GET /about`) and which of its feature groups it
/// serves. A feature is hidden once the hub answered its list `404 not_found`, or when `/about`
/// lists the features and leaves it out; it shows again as soon as its list answers. Kept in the
/// app's defaults so a hidden tab does not flash at launch.
@Observable @MainActor
final class HubCapabilities {
    private(set) var about: HubAbout?
    private(set) var missing: Set<HubFeature>

    @ObservationIgnored private let defaults: UserDefaults?
    /// The missing features the App Group and `onChange` were last told about.
    @ObservationIgnored private var announced: Set<HubFeature>?
    nonisolated private static let key = "lineup.hub-capabilities"

    /// The name last saved, for copy built outside the views (titles of places and sections).
    nonisolated static var savedAssistantName: String {
        let saved = UserDefaults.standard.data(forKey: key).flatMap { try? JSONDecoder().decode(Saved.self, from: $0) }
        return (saved?.about ?? HubAbout()).displayName
    }

    init(defaults: UserDefaults? = .standard) {
        self.defaults = defaults
        let saved = defaults?.data(forKey: Self.key).flatMap { try? JSONDecoder().decode(Saved.self, from: $0) }
        about = saved?.about
        missing = saved?.missing ?? []
        KBRoot.assistantName = saved?.about?.assistantName
    }

    /// The assistant's name as the hub gives it, else "Assistant".
    var assistantName: String { (about ?? HubAbout()).displayName }

    /// Called when the features served change: the notification buttons and the widgets follow.
    @ObservationIgnored var onChange: (@MainActor () -> Void)?

    /// The live model's, for the action builders that hold no model (a row's menu).
    static weak var current: HubCapabilities?

    /// Whether the live model's hub serves a feature; everything before a model exists.
    static func offering(_ feature: HubFeature) -> Bool {
        current?.offers(feature) ?? true
    }

    func offers(_ feature: HubFeature) -> Bool { !missing.contains(feature) }

    /// Whether a place has something to show on this hub.
    func offers(_ place: Place) -> Bool {
        if place == .repos { return followsRepositories }
        return place.features.isEmpty || place.features.contains(where: offers)
    }

    /// The hub lets the user choose the repositories its dev activity follows (API level 4,
    /// `dev` on). An older hub shows nothing of it.
    var followsRepositories: Bool {
        (about?.followsRepositories ?? false) && offers(.dev)
    }

    /// "Envoyer à la session" on a failed run, a review comment or a conflict: the hub lists
    /// `dev_to_session` (hub-api.md §8.4) and serves the dev activity and the sessions.
    var sendsToSessions: Bool {
        (about?.sendsDevToSessions ?? false) && offers(HubFeature.dev) && offers(HubFeature.sessions)
    }

    /// The live model's, for the action builders that hold no model (a row's menu).
    static var sendingToSessions: Bool { current?.sendsToSessions ?? false }

    /// "Fichiers modifiés" on a GitHub PR: the hub lists `dev_pr_files` (hub-api.md §7.1).
    var readsPullRequestFiles: Bool {
        (about?.readsPullRequestFiles ?? false) && offers(HubFeature.dev)
    }

    /// "Expliquer" and "Demander…" on a hunk: the files, and the sessions to send to.
    var asksAboutHunks: Bool { sendsToSessions && readsPullRequestFiles }

    static var readingPullRequestFiles: Bool { current?.readsPullRequestFiles ?? false }
    static var askingAboutHunks: Bool { current?.asksAboutHunks ?? false }

    /// A GitHub PR's conversation, and reply, comment, react, ready or draft, close and reopen:
    /// the hub lists `dev_pr_actions` (hub-api.md §7.4).
    var actsOnPullRequests: Bool {
        (about?.actsOnPullRequests ?? false) && offers(HubFeature.dev)
    }

    static var actingOnPullRequests: Bool { current?.actsOnPullRequests ?? false }

    /// The GitHub deployments waiting for a review, at the top of Pipelines: the hub lists
    /// `dev_deployments` (hub-api.md §7.5).
    var reviewsDeployments: Bool {
        (about?.reviewsDeployments ?? false) && offers(HubFeature.dev)
    }

    /// What the notification buttons may offer: `dev_to_session` only where it is listed.
    func offersButton(_ feature: HubFeature) -> Bool {
        feature == .devToSession ? sendsToSessions : offers(feature)
    }

    /// The hub follows releases and can say so: the server's updates came with API level 2
    /// (hub-api.md §24). An older hub shows nothing of them.
    var offersUpdates: Bool { (about?.level ?? 0) >= 2 }

    /// Whether the hub serves anything of a space: one of the places of its hub.
    func offers(_ space: Space) -> Bool {
        Place.hub(space).contains(where: offers)
    }

    /// The spaces the hub serves nothing of: no tab on iPhone, no sidebar section on Mac.
    var hiddenSpaces: Set<Space> {
        Set([Space.pro, .perso].filter { !offers($0) })
    }

    /// Left out by a hub that lists its features: not worth asking for. A hub that does not
    /// list them is asked, so a feature found missing by a `404` shows again once it answers.
    func isTurnedOff(_ feature: HubFeature) -> Bool {
        about?.features != nil && !offers(feature)
    }

    /// The first feature a screen needs that the hub does not serve (turned off there, or
    /// never set up), if any.
    func missingFeature(for route: Route) -> HubFeature? {
        route.features.first { !offers($0) }
    }

    func record(_ feature: HubFeature, served: Bool) {
        let changed = served ? missing.remove(feature) != nil : missing.insert(feature).inserted
        if changed { save() }
    }

    func update(_ about: HubAbout) {
        self.about = about
        KBRoot.assistantName = about.assistantName
        if let listed = about.features {
            let known = Set(listed.compactMap(HubFeature.init(rawValue:)))
            missing = Set(HubFeature.allCases).subtracting(known)
        }
        save()
        onAbout?()
    }

    /// Told after every `/about` read (Santé's first offer).
    @ObservationIgnored var onAbout: (@MainActor () -> Void)?

    /// The hub lists Apple Health in `/about`: a hub that lists no features is not taken for one that serves it.
    var listsAppleHealth: Bool { about?.features?.contains(HubFeature.appleHealth.rawValue) == true }

    /// Asks the hub for `/about`: at launch, back in the foreground, after a switch and on a
    /// push naming `features` (hub-api.md §2.5). A hub without the route keeps the defaults.
    func refresh(using client: any HubClientProtocol) async {
        guard let about = try? await client.send(Routes.Hub.about()) else { return }
        update(about)
    }

    func forget() {
        about = nil
        KBRoot.assistantName = nil
        missing = []
        defaults?.removeObject(forKey: Self.key)
        announced = nil
        if defaults != nil {
            FeatureAvailability.missing = []
            AssistantName.forget()
        }
    }

    private struct Saved: Codable, Sendable {
        var about: HubAbout?
        var missing: Set<HubFeature>
    }

    private func save() {
        guard let data = try? JSONEncoder().encode(Saved(about: about, missing: missing)) else { return }
        defaults?.set(data, forKey: Self.key)
        // Siri, the controls and the Shortcuts sheet say the assistant's name.
        if defaults != nil { AssistantName.saved = about?.assistantName ?? "" }
        guard missing != announced else { return }
        announced = missing
        // The widgets, controls and intents read it from the App Group; the mock and the
        // previews (no defaults) never write it.
        if defaults != nil { FeatureAvailability.missing = missing }
        onChange?()
    }
}

extension Place {
    /// The hub features a place reads; empty for the places every hub has.
    var features: [HubFeature] {
        switch self {
        case .today, .timers: []
        case .chat: [.chat]
        case .knowledge: [.knowledge]
        case .pullRequests, .reviews, .pipelines, .issues, .repos: [.dev]
        case .proReminders, .persoReminders: [.reminders]
        case .handoffs: [.handoffs]
        case .sessions: [.sessions]
        // Sport and activity is one line: there when the hub has the guides or the goals.
        case .sport: [.guides, .goals]
        case .recipes, .guides: [.guides]
        case .meals: [.meals]
        case .activity: [.goals]
        case .proProjects, .persoProjects: [.projects]
        case .tasks: [.tasks]
        case .assistant: [.portrait, .dreams, .followups, .sentinel, .autonomy, .mailSend]
        case .places: [.location]
        case .mails: [.mailAutomations]
        case .watches: [.watches]
        }
    }
}

extension Route {
    /// The hub features a screen needs, all of them; empty for the screens every hub has. A
    /// screen of a feature the hub does not serve shows "turned off on your hub" instead
    /// (`RouteView`), whatever opened it: a tab, a deep link, a notification, an intent.
    var features: [HubFeature] {
        switch self {
        case .today, .hub, .timers, .search, .onboarding: []
        case .dev(.pullRequestFiles): [.dev, .devPrFiles]
        case .dev(.deployment): [.dev, .devDeployments]
        case .dev: [.dev]
        case .reminders(.sendToAssistant): [.reminders, .requests]
        case .reminders: [.reminders]
        case .handoffs(.sendToAssistant): [.handoffs, .requests]
        case .handoffs: [.handoffs]
        case .tasks: [.tasks]
        case .sessions: [.sessions]
        case .sport, .runner, .guide: [.guides]
        case .recipes(.addMeal): [.guides, .meals]
        case .recipes(.askAssistant): [.guides, .requests]
        case .recipes: [.guides]
        case .meals: [.meals]
        case .activity: [.goals]
        case .projects: [.projects]
        case .watches: [.watches]
        case .knowledge: [.knowledge]
        case .settings(let route): route.features
        case .chat: [.chat]
        }
    }
}

extension SettingsRoute {
    var features: [HubFeature] {
        switch self {
        case .followUps: [.followups]
        case .sentinel: [.sentinel]
        case .approvals: [.autonomy]
        case .portrait, .portraitFacts, .portraitGuesses: [.portrait]
        case .dreams: [.dreams]
        case .places, .placesHome: [.location]
        case .mailsHome: [.mailAutomations]
        case .mailSend: [.mailSend]
        case .repos: [.dev]
        case .section(let section): section.feature.map { [$0] } ?? []
        default: []
        }
    }
}

extension SettingsRoute.Section {
    /// The hub feature a section of Réglages is about; `nil` for this device's own.
    var feature: HubFeature? {
        switch self {
        case .workout: .guides
        case .meals: .meals
        case .health: .appleHealth
        case .sessions: .sessions
        case .accounts: .accounts
        default: nil
        }
    }
}
