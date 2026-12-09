import Foundation
import HubCore
import os

/// Where the app starts in mock mode, so a screenshot or a UI test reaches any screen without a
/// tap (ARCHITECTURE §9.2). Read only with `-HubMock 1`:
///
/// - `-HubRoute <deep link>`: starts on that route, as a link opened from outside would
///   (`hub://pr/widgets-412-117f2240`, `hub://pair?host=…&code=…`).
/// - `-HubSheet <name>`: starts with a sheet or cover presented (`Sheet` below).
/// - `-HubFeature <name>`: opens a feature's root (`today`, `dev`, `reminders`… as in `Feature`).
/// - `-HubTab today|assistant|pro|perso|search`: the iPhone tab, or the Mac sidebar's matching item;
///   `places` opens Lieux, in Perso on iPhone (as `-HubRoute hub://places`); `mails` and `repos`
///   open Mails and the followed repositories the same way. With `-HubRoute` to an item, the
///   iPhone opens the item from that tab, as a tap on its row would.
/// - `-HubFeaturesOff dev,kb,…`: features the mock hub serves as turned off (`HubFeature`'s
///   raw values), as a hub whose `/about` leaves them out.
struct LaunchOptions: Equatable {
    enum Sheet: String, CaseIterable {
        case settings
        case timers
        case reminder
        case handoff
        case mealPhoto = "meal-photo"
        case mealText = "meal-text"
        case log
        case onboarding
        case pair
        case permissions
        /// Onboarding's "Tu codes ?" step.
        case followRepos = "follow-repos"
        case palette

        var route: Route? {
            switch self {
            case .settings: .settings(.root)
            case .timers: .timers(.board)
            case .reminder: .reminders(.new(space: nil))
            case .handoff: .handoffs(.new)
            case .mealPhoto: .meals(.new(day: nil, capture: .photo))
            case .mealText: .meals(.new(day: nil, capture: .text))
            case .log: .sport(.newLog(guideID: nil))
            case .onboarding: .onboarding(.welcome)
            case .pair: .onboarding(.pair(host: nil, code: nil))
            case .permissions: .onboarding(.permissions)
            case .followRepos: .onboarding(.followRepos)
            case .palette: nil
            }
        }
    }

    var link: DeepLink?
    var sheet: Sheet?
    var feature: Feature?
    var tab: Router.Tab?
    var featuresOff: [HubFeature] = []

    static let keys = ["HubRoute", "HubSheet", "HubFeature", "HubTab", "HubFeaturesOff"]

    static func from(arguments: [String]) -> LaunchOptions {
        var options = LaunchOptions()
        if let raw = value("HubRoute", in: arguments) {
            options.link = DeepLink(raw)
            if options.link == nil { logger.error("-HubRoute \(raw, privacy: .public): not a hub:// link, ignored") }
        }
        if let raw = value("HubSheet", in: arguments) {
            options.sheet = Sheet(rawValue: raw.lowercased())
            if options.sheet == nil {
                let known = Sheet.allCases.map(\.rawValue).joined(separator: ", ")
                logger.error("-HubSheet \(raw, privacy: .public): unknown (known: \(known, privacy: .public))")
            }
        }
        if let raw = value("HubFeature", in: arguments) {
            options.feature = Feature(rawValue: raw.lowercased())
            if options.feature == nil { logger.error("-HubFeature \(raw, privacy: .public): unknown, ignored") }
        }
        if let raw = value("HubTab", in: arguments) {
            if raw.lowercased() == "places" {
                // Lieux, once a tab, is a row of Perso: the same screen, reached as a link would.
                if options.link == nil { options.link = .route(Place.places.route()) }
            } else if raw.lowercased() == "mails" {
                if options.link == nil { options.link = .route(Place.mails.route()) }
            } else if raw.lowercased() == "watches" {
                if options.link == nil { options.link = .route(Place.watches.route()) }
            } else if raw.lowercased() == "repos" {
                if options.link == nil { options.link = .route(Place.repos.route()) }
            } else {
                options.tab = Router.Tab(rawValue: raw.lowercased())
                if options.tab == nil { logger.error("-HubTab \(raw, privacy: .public): unknown, ignored") }
            }
        }
        if let raw = value("HubFeaturesOff", in: arguments) {
            for name in raw.split(separator: ",").map({ $0.trimmingCharacters(in: .whitespaces) }) where !name.isEmpty {
                if let feature = HubFeature(rawValue: name) {
                    options.featuresOff.append(feature)
                } else {
                    logger.error("-HubFeaturesOff \(name, privacy: .public): unknown feature, ignored")
                }
            }
        }
        return options
    }

    /// Puts the router where the options say. A sheet is applied last, over the route.
    @MainActor
    func apply(to model: AppModel) {
        for feature in featuresOff { model.capabilities.record(feature, served: false) }
        let router = model.router
        if let tab {
            router.tab = tab
            if router.layout == .columns {
                switch tab {
                case .today: router.sidebar = .today
                case .pro: router.sidebar = .pullRequests
                case .perso: router.sidebar = .sport
                case .assistant: router.sidebar = .assistant
                case .search: router.content = .search(.home(query: nil))
                }
            }
        }
        if let feature { open(feature, in: router) }
        if case .route(let route) = link {
            switch route {
            case _ where tab != nil && router.layout == .tabs && route.presentation == .push && !route.isList:
                // An item with a tab: opened from that tab's root, as a tap on its row would.
                router.open(route)
            case .guide, .reminders(.detail): Task { await model.reveal(route) }
            default: router.reveal(route)
            }
        }
        if case .pair(let pairing) = link { router.cover = .onboarding(.pair(host: pairing.host, code: pairing.code)) }
        if let sheet {
            if sheet == .palette {
                router.isPalettePresented = true
            } else if let route = sheet.route {
                router.open(route)
            }
        }
    }

    @MainActor
    private func open(_ feature: Feature, in router: Router) {
        switch feature {
        case .today:
            router.tab = .today
            router.sidebar = .today
        case .search:
            router.tab = .search
            if router.layout == .columns { router.content = .search(.home(query: nil)) }
        case .settings, .onboarding, .timers, .runner:
            router.open(feature.rootRoute)
        default:
            router.reveal(feature.rootRoute)
        }
    }

    private static func value(_ key: String, in arguments: [String]) -> String? {
        guard let index = arguments.firstIndex(of: "-\(key)"), arguments.index(after: index) < arguments.endIndex else {
            return nil
        }
        let candidate = arguments[arguments.index(after: index)]
        return candidate.hasPrefix("-") && candidate.dropFirst().first?.isLetter == true ? nil : candidate
    }

    private static let logger = Logger(subsystem: "lineup", category: "launch")
}
