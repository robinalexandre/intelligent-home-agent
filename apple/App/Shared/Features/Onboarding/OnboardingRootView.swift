import HubCore
import HubDesign
import SwiftUI

/// First run and pairing (DESIGN §9.1), a full-screen cover on iPhone and a sheet on Mac:
/// Bienvenue, Appairage, Autorisations, then "Par quoi commencer ?". A pairing link opened from
/// outside starts on the confirmation, which always shows the server before anything is sent.
struct OnboardingRootView: View {
    let route: OnboardingRoute

    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var step: OnboardingStep
    @State private var pairing = PairingModel()
    /// First run: after pairing, the flow goes on to the permissions.
    @State private var isFirstRun: Bool
    /// "Oui" to following repositories: their screen opens once the flow closes.
    @State private var opensRepos = false

    init(route: OnboardingRoute) {
        self.route = route
        _step = State(initialValue: OnboardingStep(route))
        if case .welcome = route { _isFirstRun = State(initialValue: true) } else { _isFirstRun = State(initialValue: false) }
    }

    var body: some View {
        ZStack {
            Color.hubGroupedBackground.ignoresSafeArea()
            content
                .id(step.id)
                .transition(transition)
        }
        .animation(HubMotion.adapted(HubMotion.spring, reduceMotion: reduceMotion), value: step.id)
        .toolbar {
            // Navigation first (DESIGN §19.2 rule 3): with a Back, Close follows it in the same
            // group, so the folded strip lists Back above Close.
            if step.allowsBack {
                ToolbarItemGroup(placement: .navigation) {
                    Button(OnboardingCopy.string("onboarding.back"), systemImage: "chevron.backward") { go(back: true) }
                        .labelStyle(.iconOnly)
                    if canClose { closeButton }
                }
            } else if canClose {
                ToolbarItem(placement: .cancellationAction) { closeButton }
            }
        }
        #if os(iOS)
            .toolbarBackgroundVisibility(.hidden, for: .navigationBar)
            .navigationBarTitleDisplayMode(.inline)
        #endif
        .interactiveDismissDisabled(!canClose)
        .onAppear {
            if model.pairing == .unpaired { isFirstRun = true }
        }
        .onChange(of: route) { _, route in follow(route) }
        // The same link opened again leaves the route unchanged: the request count moves.
        .onChange(of: model.pairingRequests) { follow(route) }
    }

    private func follow(_ route: OnboardingRoute) {
        if let next = step.following(route, isWorking: pairing.phase == .working) {
            pairing.reset()
            step = next
        }
    }

    private var closeButton: some View {
        Button(OnboardingCopy.string("onboarding.close"), systemImage: "xmark") { model.router.cover = nil }
    }

    @ViewBuilder private var content: some View {
        switch step {
        case .welcome:
            WelcomeStep { go(to: .hub) } tryDemo: { model.enterDemo() }
        case .hub:
            HubAddressStep(pairing: pairing) { go(to: .pair) }
        case .pair:
            PairStep(pairing: pairing) { target in go(to: .confirm(target)) }
        case .confirm(let target):
            ConfirmStep(target: target, pairing: pairing, currentHost: model.savedHost) {
                Task { await confirm(target) }
            } other: {
                pairing.reset()
                go(to: .pair)
            }
        case .invalidLink(let host):
            InvalidLinkStep(host: host) { go(to: .pair) }
        case .paired(let host):
            PairedStep(host: host)
        case .permissions:
            PermissionsStep { Task { await afterPermissions() } }
        case .repos:
            FollowReposStep { opens in
                opensRepos = opens
                if route == .followRepos {
                    finish()
                } else {
                    go(to: .start)
                }
            }
        case .start:
            StartStep { scope in
                model.scope = scope
                finish()
            }
        }
    }

    /// "Tu codes ?" comes next only on a hub that lets the user choose the repositories it
    /// follows, and only once on this device.
    private func afterPermissions() async {
        step = await ReposOnboarding.isOffered(model: model) ? .repos : .start
    }

    /// The flow closes; a "yes" to following repositories lands on their screen.
    private func finish() {
        model.router.cover = nil
        if opensRepos { model.router.reveal(Place.repos.route()) }
    }

    private var canClose: Bool {
        !(isFirstRun && model.pairing.needsPairing) && !step.isPairing && pairing.phase != .working
    }

    private var transition: AnyTransition {
        reduceMotion ? .opacity : .asymmetric(
            insertion: .move(edge: .trailing).combined(with: .opacity),
            removal: .move(edge: .leading).combined(with: .opacity))
    }

    private func go(to next: OnboardingStep) {
        step = next
    }

    private func go(back: Bool) {
        switch step {
        case .hub: step = .welcome
        case .pair: step = .hub
        case .confirm, .invalidLink: step = .pair
        default: break
        }
    }

    private func confirm(_ target: PairingTarget) async {
        await pairing.pair(target, model: model)
        guard case .paired(let host) = pairing.phase else { return }
        step = .paired(host: host)
        try? await Task.sleep(for: .seconds(1.4))
        switch model.mode {
        case .live:
            model.session?.reload(opening: isFirstRun ? .onboarding(.permissions) : nil)
        case .mock:
            Task { await model.refreshHub(nil) }
            if isFirstRun { step = .permissions } else { model.router.cover = nil }
        }
    }
}

enum OnboardingStep: Hashable {
    case welcome
    /// The hub's address, checked before any code is asked for.
    case hub
    case pair
    case confirm(PairingTarget)
    /// A link whose host the client would not call.
    case invalidLink(host: String)
    case paired(host: String)
    case permissions
    /// "Tu codes ?": following repositories, optional.
    case repos
    case start

    init(_ route: OnboardingRoute) {
        switch route {
        case .welcome: self = .welcome
        case .permissions: self = .permissions
        case .followRepos: self = .repos
        case .pair(let host, let code):
            guard let link = PairingLink(host: host, code: code) else {
                self = .pair
                return
            }
            if let target = PairingTarget(link) {
                self = .confirm(target)
            } else {
                self = .invalidLink(host: link.host)
            }
        }
    }

    var id: String {
        switch self {
        case .welcome: "welcome"
        case .hub: "hub"
        case .pair: "pair"
        case .confirm(let target): "confirm-\(target.link.host)-\(target.link.code)"
        case .invalidLink: "invalid"
        case .paired: "paired"
        case .permissions: "permissions"
        case .repos: "repos"
        case .start: "start"
        }
    }

    /// The step a new route moves the flow to while it is on screen: a pairing link opened from
    /// outside goes to its confirmation. `nil` keeps the step: nothing new, or a request running.
    func following(_ route: OnboardingRoute, isWorking: Bool) -> OnboardingStep? {
        guard !isWorking, case .pair(let host, let code) = route, host != nil, code != nil else { return nil }
        let next = OnboardingStep(route)
        return next == self ? nil : next
    }

    var allowsBack: Bool {
        switch self {
        case .hub, .pair, .invalidLink: true
        default: false
        }
    }

    /// While the request runs or just succeeded, nothing closes the flow.
    var isPairing: Bool {
        if case .paired = self { return true }
        return false
    }

    /// 1, 2 or 3 of DESIGN §9.1.
    var number: Int {
        switch self {
        case .welcome: 1
        case .hub, .pair, .confirm, .invalidLink, .paired: 2
        case .permissions, .repos, .start: 3
        }
    }
}

#Preview("Bienvenue") {
    NavigationStack { OnboardingRootView(route: .welcome) }
        .previewEnvironment()
}

#Preview("Tu codes ?") {
    NavigationStack { OnboardingRootView(route: .followRepos) }
        .previewEnvironment()
}

#Preview("Confirmation") {
    NavigationStack { OnboardingRootView(route: .pair(host: "hub.example.com", code: "K7M4P9X2QF")) }
        .previewEnvironment()
}
