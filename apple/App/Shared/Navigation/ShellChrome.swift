import HubCore
import HubDesign
import HubStore
import SwiftUI

/// Which column of the shell a route is drawn in, so a feature that shows a list on iPhone and
/// a list plus a canvas on Mac (Savoir) knows where it is. Nothing reads the device or the pose.
enum ShellColumn: Hashable, Sendable {
    /// iPhone: the list, or the only pane.
    case single
    /// Mac: the list column.
    case content
    /// iPhone two panes and the Mac detail column.
    case detail
    /// A sheet, an inspector or a cover.
    case presented
}

extension EnvironmentValues {
    @Entry var shellColumn: ShellColumn = .single
}

/// The compose menu (DESIGN §3.1): on Aujourd'hui every entry of the scope, on a hub only that
/// space's, on the Mac toolbar everything.
struct ComposeMenu: View {
    let space: Space?
    @Environment(AppModel.self) private var model

    enum Entry: String, CaseIterable {
        case reminder
        case mealPhoto = "meal-photo"
        case mealText = "meal-text"
        case log
        case handoff
        case timer

        /// The Home Screen quick action of the same entry (`UIApplicationShortcutItems`):
        /// `$(LINEUP_ID_PREFIX).compose.<entry>`, so a build installed over another one with the
        /// same prefix answers the quick actions the system already shows.
        static func shortcutPrefix(idPrefix: String = LineupIdentity.idPrefix) -> String {
            LineupIdentity.scoped("compose.", prefix: idPrefix)
        }

        init?(shortcutType: String, idPrefix: String = LineupIdentity.idPrefix) {
            let prefix = Self.shortcutPrefix(idPrefix: idPrefix)
            guard shortcutType.hasPrefix(prefix) else { return nil }
            self.init(rawValue: String(shortcutType.dropFirst(prefix.count)))
        }

        var title: String {
            switch self {
            case .reminder: ShellCopy.string("shell.compose.reminder")
            case .mealPhoto: ShellCopy.string("shell.compose.meal_photo")
            case .mealText: ShellCopy.string("shell.compose.meal_text")
            case .log: ShellCopy.string("shell.compose.log")
            case .handoff: ShellCopy.string("shell.compose.handoff")
            case .timer: ShellCopy.string("shell.compose.timer")
            }
        }

        var symbol: String {
            switch self {
            case .reminder: "bell.badge"
            case .mealPhoto: "camera"
            case .mealText: "square.and.pencil"
            case .log: "checkmark.circle"
            case .handoff: "arrow.left.arrow.right"
            case .timer: "timer"
            }
        }

        var spaces: Set<Space> {
            switch self {
            case .reminder: [.pro, .perso]
            case .handoff: [.pro]
            case .mealPhoto, .mealText, .log, .timer: [.perso]
            }
        }

        /// A timer lives on the device; every other entry writes to the hub.
        var writesToHub: Bool { self != .timer }

        func route(in space: Space?) -> Route {
            switch self {
            case .reminder: .reminders(.new(space: space))
            case .mealPhoto: .meals(.new(day: nil, capture: .photo))
            case .mealText: .meals(.new(day: nil, capture: .text))
            case .log: .sport(.newLog(guideID: nil))
            case .handoff: .handoffs(.new)
            case .timer: .timers(.new)
            }
        }
    }

    var entries: [Entry] {
        // An entry of a feature turned off on the hub is not offered (hub-api.md §2.5).
        Entry.allCases.filter {
            (space == nil || $0.spaces.contains(space!)) && model.capabilities.missingFeature(for: $0.route(in: space)) == nil
        }
    }

    var body: some View {
        Menu {
            ForEach(entries, id: \.self) { entry in
                Button(entry.title, systemImage: entry.symbol) { model.compose(entry, in: space) }
            }
        } label: {
            Label(ShellCopy.string("shell.compose"), systemImage: "plus")
        }
        .menuIndicator(.hidden)
    }
}

extension AppModel {
    /// A compose entry from the menu or a Home Screen quick action. Unpaired, the hub refuses
    /// writes (DESIGN §9.2): the toast says so instead of opening a form that cannot be sent.
    func compose(_ entry: ComposeMenu.Entry, in space: Space?) {
        if entry.writesToHub, pairing.needsPairing {
            let message = pairing == .unpaired ? ShellCopy.string("shell.banner.unpaired") : CommonCopy.string("banner.unpaired")
            toasts.show(ToastItem(message, symbol: pairing == .unpaired ? "lock.fill" : "lock.slash.fill", symbolColor: .hub.statusAttention))
            return
        }
        router.open(entry.route(in: space))
    }
}

/// Under the bar of the screen it sits on, on every screen of the main window (DESIGN §9.2):
/// "Cet appareil n'est plus appairé." after a `401`, "Cet appareil n'est pas encore appairé."
/// on a device that never was. Cached content stays readable under it.
/// Once per window: beside a list, the detail pane leaves it to the list's.
/// In the demo a person chose, the same place says it is a demo, with the way out.
struct UnpairedBanner: ViewModifier {
    var isShown = true
    @Environment(AppModel.self) private var model

    func body(content: Content) -> some View {
        content.safeAreaBar(edge: .top) {
            if isShown, model.mode.isDemo {
                demoBanner
                    .padding(.horizontal, Spacing.screenMargin)
                    .padding(.bottom, Spacing.s)
            } else if isShown, model.pairing.needsPairing {
                banner
                    .padding(.horizontal, Spacing.screenMargin)
                    .padding(.bottom, Spacing.s)
                    .transition(.move(edge: .top).combined(with: .opacity))
            }
        }
        .animation(HubMotion.spring, value: model.pairing.needsPairing)
    }

    private var demoBanner: SourceBanner {
        let model = model
        return SourceBanner(
            ShellCopy.string("shell.banner.demo"), symbol: "play.rectangle.on.rectangle", tone: .caution,
            action: SourceBanner.Action(ShellCopy.string("shell.banner.demo.action")) { model.leaveDemo() })
    }

    private var banner: SourceBanner {
        let router = model.router
        let pair: @MainActor () -> Void = { router.cover = .onboarding(.pair(host: nil, code: nil)) }
        guard model.pairing == .unpaired else { return SourceBanner.unpaired(pair: pair) }
        return SourceBanner(
            ShellCopy.string("shell.banner.unpaired"), symbol: "lock.fill",
            action: SourceBanner.Action(ShellCopy.string("shell.banner.unpaired.action"), perform: pair))
    }
}

extension View {
    func unpairedBanner(isShown: Bool = true) -> some View { modifier(UnpairedBanner(isShown: isShown)) }

    /// Every `Route` pushed on this stack, through the feature registry.
    func routeDestinations() -> some View {
        navigationDestination(for: Route.self) { RouteView(route: $0) }
    }
}

/// `hub://` links met inside the app (a PR named in a handoff, a fiche linked from another)
/// open in place, as `Router.follow(_:from:)` says for where they were met, and so do the
/// universal links of a screen of the app; any other https link goes to the browser. A guide's
/// link opens its programme or its recipe. A pairing link never opens: it is refused here,
/// whatever its text says.
struct InAppLinks: ViewModifier {
    var origin: LinkOrigin = .list
    @Environment(AppModel.self) private var model

    func body(content: Content) -> some View {
        content.environment(\.openURL, OpenURLAction { url in
            let origin = origin
            guard let scheme = url.scheme?.lowercased(), DeepLink.schemes.contains(scheme) else {
                guard case .route(let route)? = DeepLink(url) else { return .systemAction }
                Task { await model.follow(route, from: origin) }
                return .handled
            }
            switch DeepLink(url) {
            case .route(let route):
                Task { await model.follow(route, from: origin) }
                return .handled
            case .pair:
                model.toasts.show(ToastItem(ShellCopy.string("shell.links.pair_refused"), symbol: "lock.shield", symbolColor: .hub.statusAttention))
                return .discarded
            case nil:
                return .discarded
            }
        })
    }
}

/// The sheets, inspectors and covers the router asks for over the main window, each in its own
/// stack. A sheet that describes what is under it takes the trailing placement on the open Duo
/// (DESIGN §19.2). On the Mac the inspector is the detail column's own (`ShellInspector`, in
/// `RootSplitView`): applied around the whole split view it would wrap the three columns in a
/// fourth. A sheet opened while a cover is up is presented by the cover (`PresentedRoute`).
struct ShellPresentations: ViewModifier {
    @Environment(AppModel.self) private var model

    func body(content: Content) -> some View {
        let router = model.router
        content
            .sheet(isPresented: router.presentation(\.sheet, where: { !$0.isInspector })) {
                if let route = router.sheet { PresentedRoute(route: route, kind: .sheet, model: model) }
            }
            #if os(iOS)
                .modifier(ShellInspector(key: \.sheet))
                .fullScreenCover(isPresented: router.presentation(\.cover, where: { _ in true })) {
                    if let route = router.cover { PresentedRoute(route: route, kind: .cover, model: model) }
                }
            #else
                .sheet(isPresented: router.presentation(\.cover, where: \.isOnboarding)) {
                    if let route = router.cover {
                        PresentedRoute(route: route, kind: .cover, model: model).frame(width: 520, height: 640)
                    }
                }
            #endif
    }
}

/// The inspector sheet held at `key`: trailing sheet on iPhone, inspector column on Mac.
struct ShellInspector: ViewModifier {
    let key: ReferenceWritableKeyPath<Router, Route?>
    @Environment(AppModel.self) private var model

    func body(content: Content) -> some View {
        let router = model.router
        let kind: PresentedRoute.Kind = key == \Router.coverSheet ? .coverSheet : .sheet
        content.inspectorSheet(isPresented: router.presentation(key, where: \.isInspector)) {
            if let route = router[keyPath: key] { PresentedRoute(route: route, kind: kind, model: model) }
        }
    }
}

/// A sheet, an inspector or a cover: the route in its own stack, with the shell's environment.
/// A cover presents the sheets opened while it is up, and keeps its stack in the router so a
/// push made from it lands there (ARCHITECTURE §4.1).
struct PresentedRoute: View {
    enum Kind: Hashable {
        case sheet
        case cover
        case coverSheet

        var origin: LinkOrigin {
            switch self {
            case .sheet: .sheet
            case .cover: .cover
            case .coverSheet: .coverSheet
            }
        }
    }

    let route: Route
    let kind: Kind
    let model: AppModel

    var body: some View {
        stack
            .environment(\.shellColumn, .presented)
            .modifier(InAppLinks(origin: kind.origin))
            .lineupEnvironment(model)
            .undoToast(model.toasts)
            .tint(Color.hub.tint)
            #if os(iOS)
            .modifier(SettingsSheetSizing(isSettings: kind == .sheet && isSettings))
            #endif
    }

    private var isSettings: Bool {
        if case .settings = route { true } else { false }
    }

    @ViewBuilder private var stack: some View {
        if kind == .cover {
            NavigationStack(path: Bindable(model.router).coverPath) {
                RouteView(route: route)
                    .routeDestinations()
            }
            .modifier(CoverSheets(model: model))
        } else {
            NavigationStack {
                RouteView(route: route)
                    .routeDestinations()
            }
        }
    }
}

#if os(iOS)
/// Réglages opens a section beside its list once its sheet is 600 pt wide. The form sheet of an
/// iPad is just that wide, which left both panes cramped; a page sheet gives them room. On an
/// iPhone a page sheet is the same sheet as before.
private struct SettingsSheetSizing: ViewModifier {
    let isSettings: Bool

    func body(content: Content) -> some View {
        if isSettings {
            content.presentationSizing(.page)
        } else {
            content
        }
    }
}
#endif

/// The sheet and the inspector a cover presents over itself.
private struct CoverSheets: ViewModifier {
    let model: AppModel

    func body(content: Content) -> some View {
        let router = model.router
        content
            .sheet(isPresented: router.presentation(\.coverSheet, where: { !$0.isInspector })) {
                if let route = router.coverSheet { PresentedRoute(route: route, kind: .coverSheet, model: model) }
            }
            .modifier(ShellInspector(key: \.coverSheet))
    }
}

extension Router {
    /// Shown while `key` holds a route that passes `test`; dismissing clears it.
    func presentation(_ key: ReferenceWritableKeyPath<Router, Route?>, where test: @escaping (Route) -> Bool) -> Binding<Bool> {
        Binding {
            self[keyPath: key].map(test) ?? false
        } set: { shown in
            if !shown, let route = self[keyPath: key], test(route) { self[keyPath: key] = nil }
        }
    }
}

extension View {
    func shellPresentations() -> some View { modifier(ShellPresentations()) }
    func inAppLinks(_ origin: LinkOrigin = .list) -> some View { modifier(InAppLinks(origin: origin)) }
}

#if os(iOS)
    /// The Réglages button of Aujourd'hui (DESIGN §3.1), a sheet.
    struct SettingsButton: View {
        @Environment(Router.self) private var router

        var body: some View {
            Button(ShellCopy.string("shell.settings"), systemImage: "gearshape") {
                router.open(.settings(.root))
            }
        }
    }
#endif
