import HubCore
import Observation
import SwiftUI

/// Where the app is (ARCHITECTURE §4, DESIGN §19.5): the iPhone tab and, per tab, the ordered
/// path of what its root opened; the Mac sidebar item, the lists its list column opened, the
/// item of the detail column and what is pushed beyond it; the sheet, the cover and the sheet
/// over the cover. Folding the Duo is a size change, so all of it lives here, never in view state.
///
/// Features call `open(_:)` to show a route as its `presentation` says, `push(_:)` to go one
/// step deeper from a detail, and `dismiss()`. Inside lists they use `PaneLink(value: Route…)`,
/// and inside a detail `NavigationLink(value: Route…)`.
@Observable @MainActor
final class Router {
    /// The iPhone tabs, in the bar's order (DESIGN §3.1).
    enum Tab: String, Hashable, Sendable, CaseIterable {
        case today
        case assistant
        case pro
        case perso
        case search

        /// The most the iPhone bar holds before the system folds the last ones under its own
        /// "Autre" tab, which stacks a second bar above the tab's own.
        static let barCapacity = 5

        /// The tabs a hub gets: the assistant's only when the hub serves its chat or one of its
        /// screens, Pro and Perso only when it serves something of that space.
        @MainActor static func shown(by capabilities: HubCapabilities) -> [Tab] {
            allCases.filter { tab in
                switch tab {
                case .assistant: capabilities.offers(Place.chat) || capabilities.offers(Place.assistant)
                case .pro, .perso: tab.space.map { capabilities.offers($0) } ?? true
                case .today, .search: true
                }
            }
        }

        /// The hub space of a hub tab.
        var space: Space? {
            switch self {
            case .pro: .pro
            case .perso: .perso
            case .today, .assistant, .search: nil
            }
        }

        /// The tab whose root is `place`, for the places that have a tab of their own.
        init?(root place: Place) {
            switch place {
            case .today: self = .today
            case .assistant, .chat: self = .assistant
            default: return nil
            }
        }

        init(_ space: Space) {
            self = space == .pro ? .pro : .perso
        }
    }

    /// The iPhone tabs, or the Mac's three columns. Each platform's shell uses its own; tests
    /// drive both on the Mac.
    enum Layout: Sendable {
        case tabs
        case columns

        static var platform: Layout {
            #if os(macOS)
                .columns
            #else
                .tabs
            #endif
        }
    }

    let layout: Layout

    init(layout: Layout = .platform) {
        self.layout = layout
    }

    var tab: Tab = .today
    /// iPhone: per tab, what its root opened, in order. Its leading lists sit in the list pane
    /// when the Duo shows two panes, the first item after them is the detail pane, the rest is
    /// pushed beyond it (`AdaptivePanes`). One stack otherwise.
    var stacks: [Tab: [Route]] = [:]

    /// Mac: the sidebar item; choosing one starts its list afresh.
    var sidebar: Place? = .today {
        didSet {
            guard sidebar != oldValue else { return }
            contentPath = []
            showDetail(nil)
            searchQuery = ""
        }
    }
    /// Mac: the lists the list column opened beyond the sidebar item's own (Historique from
    /// Sport, the reminders of both spaces), in order; Back pops them.
    var contentPath: [Route] = [] {
        didSet {
            if contentPath != oldValue { showDetail(nil) }
        }
    }
    /// Mac: the item of the detail column, and what is pushed beyond it.
    private(set) var detail: Route?
    var detailPath: [Route] = []
    /// Mac: the toolbar search field; a query shows Recherche in the list column.
    var searchQuery = ""
    /// Mac: the ⌘K palette over the window (A17 fills the panel).
    var isPalettePresented = false

    /// A sheet over the main window (the tab view, the split view).
    var sheet: Route?
    /// The runner, the cooking stepper, the photo viewer, onboarding: a full-screen cover on
    /// iPhone, its own window on Mac (onboarding: a sheet on the main window).
    var cover: Route? {
        didSet {
            guard cover != oldValue else { return }
            coverSheet = nil
            if !coverPath.isEmpty { coverPath = NavigationPath() }
        }
    }
    /// A sheet opened while a cover is up, presented from the cover itself (Ingrédients from the
    /// stepper, Minuteurs from the runner): one view presents one sheet.
    var coverSheet: Route?
    /// What the cover pushed on its own stack (a link followed from a step, the Bilan).
    var coverPath = NavigationPath()
    /// Mac: the cover's window is the key window, so a sheet opened now belongs to it.
    var isCoverWindowActive = false
    /// A fiche asked for while Savoir is, or is about to be, on screen. Savoir shows it in its
    /// own sheet, beside the map or in its inspector: one presentation, never the router's
    /// sheet or inspector over Savoir's.
    var pendingNote: String?
    var isKnowledgeOnScreen = false
    /// iPhone: Savoir's fiche has a pane of its own (two panes), so closing its sheet on a
    /// resize keeps the selection.
    var knowledgeHasTwoPanes = false

    /// Mac: the deepest list of the column; `nil` is the sidebar item's own list.
    var content: Route? {
        get { contentPath.last }
        set { contentPath = newValue.map { [$0] } ?? [] }
    }

    /// Mac: the sidebar item's own list, at the root of the list column.
    var listRoot: Route { (sidebar ?? .today).route() }

    /// Mac: the route the list column shows.
    var contentRoute: Route {
        if !searchQuery.isEmpty { return .search(.home(query: searchQuery)) }
        return contentPath.last ?? listRoot
    }

    /// Mac: an item sits beside the list. With none, the list fills the window rather than
    /// leave an empty column; Savoir always fills it, its fiche being its own.
    var showsDetailColumn: Bool {
        guard detail != nil else { return false }
        if case .knowledge(.home) = contentRoute { return false }
        return true
    }

    /// iPhone: the path of the current tab.
    var stack: [Route] {
        get { stacks[tab] ?? [] }
        set { stacks[tab] = newValue }
    }

    /// Shows `route` as its presentation says. A list replaces the list column on Mac (Back
    /// leads to the list before) and slides in on iPhone; an item lands in the detail. A sheet
    /// opened while a cover is up is the cover's; a push made while a cover is up comes from
    /// the cover (`pushUnderCover(_:)`).
    func open(_ route: Route) {
        switch route.presentation {
        case .sheet:
            if isKnowledgeOnScreen, case .knowledge(.note(let id)) = route, !sheetsGoOverCover {
                pendingNote = id
            } else if sheetsGoOverCover {
                coverSheet = route
            } else {
                sheet = route
            }
        case .cover:
            cover = route
        case .push:
            switch layout {
            case .columns:
                if route.isList {
                    if contentPath.last != route, contentRoute != route { contentPath.append(route) }
                } else {
                    showDetail(route)
                }
            case .tabs:
                if pushUnderCover(route) { return }
                stack.append(route)
            }
        }
    }

    /// One step deeper than what the detail shows.
    func push(_ route: Route) {
        switch layout {
        case .columns:
            if detail == nil { showDetail(route) } else { detailPath.append(route) }
        case .tabs:
            if pushUnderCover(route) { return }
            stack.append(route)
        }
    }

    /// Mac: `route` as the detail column's item, nothing pushed beyond it.
    func showDetail(_ route: Route?) {
        if route != detail { detail = route }
        if !detailPath.isEmpty { detailPath = [] }
    }

    /// Closes what is on top: the cover's sheet, then the cover, then the sheet.
    func dismiss() {
        if coverSheet != nil {
            coverSheet = nil
        } else if cover != nil {
            cover = nil
        } else {
            sheet = nil
        }
    }

    /// Closes `route` wherever it is presented; a route pushed inside a presentation closes
    /// what is on top.
    func dismiss(_ route: Route) {
        if coverSheet == route {
            coverSheet = nil
        } else if cover == route {
            cover = nil
        } else if sheet == route {
            sheet = nil
        } else {
            dismiss()
        }
    }

    /// A space the hub serves nothing of has no tab, nor a sidebar section on Mac: what was
    /// opened there (a link, a notification) lands on Aujourd'hui instead, its deepest screen
    /// above it, which says the feature is off on the hub.
    func leave(hidden spaces: Set<Space>) {
        switch layout {
        case .tabs:
            guard let space = tab.space, spaces.contains(space) else { return }
            let deepest = stacks[tab]?.last
            stacks[tab] = []
            tab = .today
            stacks[.today] = deepest.map { [$0] } ?? []
        case .columns:
            guard let place = sidebar, let space = place.space, spaces.contains(space) else { return }
            let deepest = detailPath.last ?? detail ?? contentPath.last ?? place.route()
            sidebar = .today
            showDetail(deepest)
        }
    }

    /// Back to the tab's root, nothing opened.
    func popToRoot(_ tab: Tab) {
        stacks[tab] = []
    }

    func stack(for tab: Tab) -> Binding<[Route]> {
        Binding { self.stacks[tab] ?? [] } set: { self.stacks[tab] = $0 }
    }

    /// A `hub://` link followed inside the app (ARCHITECTURE §4.1). From a sheet, the sheet
    /// closes first so the route does not open unseen under it; from a detail, the route goes
    /// one step deeper with Back to that detail; from a list or a cover, as `open(_:)` says.
    func follow(_ route: Route, from origin: LinkOrigin) {
        if route.presentation == .push {
            switch origin {
            case .sheet: sheet = nil
            case .coverSheet: coverSheet = nil
            case .list, .detail, .cover: break
            }
        }
        if origin == .detail, route.presentation == .push {
            push(route)
        } else {
            open(route)
        }
    }

    /// Opens a route from outside the current screen (a notification, a widget, a deep link, a
    /// launch argument): an item lands under the list that holds it, with Back leading there,
    /// in its hub on iPhone and under its sidebar item on Mac. `place` overrides the list when
    /// the caller knows better than the route (a reminder's space, a guide's kind); with no
    /// place known, Aujourd'hui. The scope is left as it is (DESIGN §2.2).
    ///
    /// What is on screen: a sheet from outside replaces the sheet (over the cover while one is
    /// up); a pushed route closes the sheets and the photo viewer, and keeps the runner, the
    /// stepper and onboarding, under which it lands.
    func reveal(_ route: Route, under place: Place? = nil) {
        switch route.presentation {
        case .sheet:
            if sheetsGoOverCover { coverSheet = nil } else { sheet = nil }
            if case .knowledge(.note(let id)) = route {
                showParent(of: route)
                // Savoir opens under the link and shows the fiche itself.
                if !sheetsGoOverCover {
                    pendingNote = id
                    return
                }
            }
            open(route)
            return
        case .cover:
            coverSheet = nil
            if cover == nil { sheet = nil }
            open(route)
            return
        case .push:
            uncover()
        }
        let place = place ?? Place.parent(of: route) ?? .today
        switch layout {
        case .columns:
            sidebar = place
            searchQuery = ""
            if place.route() == route {
                content = nil
            } else if route.isList {
                content = route
            } else {
                content = nil
                showDetail(route)
            }
        case .tabs:
            switch (route, place) {
            case (.search(.home(query: .none)), _):
                tab = .search
                popToRoot(.search)
            case (.search, _):
                tab = .search
                stacks[.search] = [route]
            case (.today(.inbox), _):
                tab = .today
                popToRoot(.today)
            default:
                // Aujourd'hui and Assistant: the place is the tab's root view. The chat is the
                // assistant tab's root when the hub serves it.
                if let target = Tab(root: place) {
                    tab = target
                    let isRoot = route == place.route() || route == .chat(.thread)
                    stacks[target] = isRoot ? [] : [route]
                    return
                }
                let hub = place.phoneHub ?? tab.space ?? .pro
                let target = Tab(hub)
                tab = target
                let list = place.route(from: hub)
                stacks[target] = route == list || route.isList ? [route] : [list, route]
            }
        }
    }

    /// A sheet opened now is presented from the cover: always on iPhone, where the cover hides
    /// the window; on Mac when the cover's window is the key one, or for onboarding's sheet.
    private var sheetsGoOverCover: Bool {
        guard let cover else { return false }
        return layout == .tabs || cover.isOnboarding || isCoverWindowActive
    }

    /// iPhone, a push made while a cover is up: it can only come from the cover. The runner,
    /// the stepper and onboarding keep their cover and push on its stack, Back leading to them;
    /// the photo viewer closes and the route opens in the tab. `true` when pushed in the cover.
    private func pushUnderCover(_ route: Route) -> Bool {
        guard layout == .tabs, let cover else { return false }
        coverSheet = nil
        if cover.keepsCover {
            coverPath.append(route)
            return true
        }
        self.cover = nil
        sheet = nil
        return false
    }

    /// Before a pushed route from outside: the sheets close; on iPhone the photo viewer closes
    /// too, while the runner, the stepper and onboarding stay, the route waiting under them. A
    /// Mac cover is its own window and hides nothing.
    private func uncover() {
        coverSheet = nil
        guard layout == .tabs, let cover else {
            sheet = nil
            return
        }
        if cover.keepsCover { return }
        self.cover = nil
        sheet = nil
    }

    /// The list a sheet belongs over, for a fiche opened from a link.
    private func showParent(of route: Route) {
        guard let place = Place.parent(of: route) else { return }
        switch layout {
        case .columns:
            sidebar = place
        case .tabs:
            let hub = tab.space ?? .pro
            tab = Tab(hub)
            stacks[tab] = [place.route(from: hub)]
        }
    }
}

/// Where a link was followed from (`Router.follow(_:from:)`).
enum LinkOrigin: Hashable, Sendable {
    /// A list, the iPhone's single pane, or anywhere the shell did not say.
    case list
    /// A detail: the iPhone's detail pane, the Mac's detail column.
    case detail
    /// A sheet over the main window.
    case sheet
    /// A cover (the runner, the stepper, the photo viewer, onboarding).
    case cover
    /// A sheet over a cover.
    case coverSheet
}

extension Route {
    /// A route that shows a list rather than one item.
    var isList: Bool {
        switch self {
        case .today(.inbox), .hub: true
        case .dev(let route):
            switch route {
            case .pullRequests, .reviews, .pipelines, .issues, .repos: true
            default: false
            }
        case .reminders(.list), .handoffs(.list), .tasks(.list), .sessions(.list), .sessions(.search): true
        case .sport(.home), .sport(.history), .recipes(.list), .meals(.day), .knowledge(.home), .search: true
        // The assistant's card is the list of its screens: on the open Duo it takes the list
        // pane, Back leading to the chat, and the screen it opens shows beside it.
        case .settings(.assistantHome), .settings(.assistantCard), .settings(.placesHome), .settings(.mailsHome), .watches(.list), .activity, .projects(.list), .chat(.threads): true
        default: false
        }
    }

    /// A sheet that describes what is under it: trailing on the open Duo, the inspector on Mac
    /// (DESIGN §19.2 rule 8).
    var isInspector: Bool {
        switch self {
        case .knowledge(.note), .sessions(.outline), .sport(.exercise), .timers: true
        default: false
        }
    }

    var isOnboarding: Bool {
        if case .onboarding = self { return true }
        return false
    }

    /// A cover a pushed route never closes: a workout or a recipe in progress, and onboarding.
    /// The photo viewer is the only cover that does.
    var keepsCover: Bool {
        switch self {
        case .runner, .recipes(.stepper), .onboarding: true
        default: false
        }
    }
}
