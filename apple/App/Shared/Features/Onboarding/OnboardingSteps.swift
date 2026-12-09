import HubCore
import HubDesign
import SwiftUI

// The steps of DESIGN §9.1. Each is one column of at most 480 pt, its actions pinned above the
// bottom edge of the content, so the Duo's cover display, the open inner display and the Mac
// sheet all read the same.

/// One step: the dots, a title, a sentence, its content, and the actions under it.
struct OnboardingPage<Content: View, Actions: View>: View {
    let step: Int?
    let title: String
    let detail: String?
    let showsMark: Bool
    @ViewBuilder let content: Content
    @ViewBuilder let actions: Actions
    @ScaledMetric(relativeTo: .largeTitle) private var markSize: CGFloat = 84

    init(
        step: Int?, title: String, detail: String? = nil, showsMark: Bool = false, @ViewBuilder content: () -> Content,
        @ViewBuilder actions: () -> Actions
    ) {
        self.step = step
        self.title = title
        self.detail = detail
        self.showsMark = showsMark
        self.content = content()
        self.actions = actions()
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.xxl) {
                VStack(alignment: .leading, spacing: Spacing.m) {
                    if showsMark {
                        LineupMark(style: .tile)
                            .frame(width: markSize, height: markSize)
                            .shadow(color: Color.hub.brandIndigoBottom.opacity(0.25), radius: 16, y: 8)
                            .padding(.bottom, Spacing.m)
                    }
                    if let step { StepDots(current: step) }
                    Text(title)
                        .font(.hub.rootTitle(rounded: false))
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                    if let detail {
                        Text(detail)
                            .font(.hub.body)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                content
            }
            .onboardingColumn()
            .padding(.top, Spacing.l)
            .padding(.bottom, Spacing.xxl)
        }
        .scrollBounceBehavior(.basedOnSize)
        .safeAreaBar(edge: .bottom) {
            VStack(spacing: Spacing.s) { actions }
                .onboardingColumn()
                .padding(.vertical, Spacing.m)
        }
    }
}

extension View {
    /// The 480 pt column of the onboarding, centred on wide displays.
    fileprivate func onboardingColumn() -> some View {
        frame(maxWidth: 480, alignment: .leading)
            .padding(.horizontal, Spacing.xl)
            .frame(maxWidth: .infinity)
    }
}

/// Three dots, the current one long: where the person is in the three steps.
struct StepDots: View {
    let current: Int
    private let total = 3

    var body: some View {
        HStack(spacing: Spacing.xs) {
            ForEach(1...total, id: \.self) { index in
                Capsule()
                    .fill(index == current ? AnyShapeStyle(Color.hub.tint) : AnyShapeStyle(.quaternary))
                    .frame(width: index == current ? 20 : 6, height: 6)
            }
        }
        .accessibilityElement()
        .accessibilityLabel(OnboardingCopy.text("onboarding.step \(current) \(total)"))
    }
}

/// The step's one primary action: full width, capsule, the tint.
struct OnboardingPrimaryButton: View {
    let title: String
    var isWorking = false
    var isEnabled = true
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Spacing.s) {
                if isWorking { ProgressView().controlSize(.small).tint(Color.hub.onTint) }
                Text(title).font(.headline)
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, Spacing.xs)
        }
        .buttonStyle(.borderedProminent)
        .buttonBorderShape(.capsule)
        .controlSize(.large)
        .tint(Color.hub.tint)
        .keyboardShortcut(.defaultAction)
        .disabled(!isEnabled || isWorking)
    }
}

struct OnboardingSecondaryButton: View {
    let title: String
    let action: () -> Void

    var body: some View {
        Button(title, action: action)
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(Color.hub.tint)
            .buttonStyle(.borderless)
            .hubTouchTarget()
    }
}

/// A symbol on a soft tinted tile, the visual anchor of a row or card.
struct SymbolTile: View {
    let symbol: String
    var tint: Color = .hub.tint
    var size: CGFloat = 40

    @ScaledMetric(relativeTo: .body) private var scale: CGFloat = 1

    var body: some View {
        Image(systemName: symbol)
            .font(.system(size: size * 0.44 * scale, weight: .semibold))
            .symbolRenderingMode(.hierarchical)
            .foregroundStyle(tint)
            .frame(width: size * scale, height: size * scale)
            .background(tint.opacity(0.14), in: .rect(cornerRadius: Radius.control, style: .continuous))
            .accessibilityHidden(true)
    }
}

// MARK: 1. Bienvenue

struct WelcomeStep: View {
    let next: () -> Void
    /// "Essayer la démo": the app on sample data, for App Review and for anyone without a hub.
    let tryDemo: () -> Void

    var body: some View {
        OnboardingPage(step: 1, title: OnboardingCopy.string("onboarding.welcome.title"),
                       detail: OnboardingCopy.string("onboarding.welcome.tagline"), showsMark: true) {
            VStack(alignment: .leading, spacing: Spacing.xl) {
                feature("chevron.left.forwardslash.chevron.right", tint: .hub.tint, "onboarding.welcome.pro")
                feature("house", tint: .hub.domainSport, "onboarding.welcome.perso")
                feature("arrow.triangle.2.circlepath", tint: .hub.domainGuides, "onboarding.welcome.sync")
            }
        } actions: {
            OnboardingPrimaryButton(title: OnboardingCopy.string("onboarding.welcome.action"), action: next)
            OnboardingSecondaryButton(title: OnboardingCopy.string("onboarding.welcome.demo"), action: tryDemo)
                .accessibilityHint(OnboardingCopy.string("onboarding.welcome.demo.hint"))
                .accessibilityIdentifier("onboarding.welcome.demo")
        }
    }

    private func feature(_ symbol: String, tint: Color, _ key: String) -> some View {
        HStack(alignment: .top, spacing: Spacing.l) {
            SymbolTile(symbol: symbol, tint: tint)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(OnboardingCopy.string(key)).font(.hub.cardTitle)
                Text(OnboardingCopy.string("\(key).detail"))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

// MARK: 2. Le hub, then the pairing

/// The hub's https address, checked before anything else is asked: a hub found answers with its
/// assistant's name, and a bare code then pairs with it. A pairing link or QR code carries its
/// own address, so "J’ai déjà un lien d’appairage" skips the check.
struct HubAddressStep: View {
    @Bindable var pairing: PairingModel
    let next: () -> Void

    @Environment(AppModel.self) private var model
    @FocusState private var focused: Bool

    var body: some View {
        OnboardingPage(step: 2, title: OnboardingCopy.string("onboarding.hub.title"),
                       detail: OnboardingCopy.string("onboarding.hub.detail")) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text(OnboardingCopy.string("onboarding.hub.field"))
                    .hubSectionHeaderStyle()
                TextField(OnboardingCopy.string("onboarding.hub.field"), text: $pairing.hubAddress,
                          prompt: Text(OnboardingCopy.string("onboarding.hub.field.prompt")))
                    .textFieldStyle(.plain)
                    .font(.hub.ref(.body))
                    .autocorrectionDisabled()
                    #if os(iOS)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.URL)
                    #endif
                    .focused($focused)
                    .submitLabel(.go)
                    .onSubmit(primary)
                    .onChange(of: pairing.hubAddress) { pairing.editHubAddress() }
                    .padding(.horizontal, Spacing.m)
                    .frame(minHeight: HubSize.touchTarget)
                    .background(Color.hubSecondaryGroupedBackground, in: .rect(cornerRadius: Radius.control, style: .continuous))
                status
            }
        } actions: {
            OnboardingPrimaryButton(
                title: primaryTitle, isWorking: pairing.hubCheck == .checking,
                isEnabled: !pairing.hubAddress.trimmingCharacters(in: .whitespaces).isEmpty,
                action: primary)
            OnboardingSecondaryButton(title: OnboardingCopy.string("onboarding.hub.have_link"), action: next)
        }
        .onAppear { focused = pairing.hubAddress.isEmpty }
    }

    @ViewBuilder private var status: some View {
        switch pairing.hubCheck {
        case .found(let host, let name):
            Label(OnboardingCopy.text("onboarding.hub.found \(name) \(host)"), systemImage: "checkmark.seal.fill")
                .font(.hub.footnote)
                .foregroundStyle(Color.hub.statusOkText)
        case .failed(let message):
            Label(message, systemImage: "exclamationmark.circle.fill")
                .font(.hub.footnote)
                .foregroundStyle(Color.hub.statusAttentionText)
        case .idle, .checking:
            EmptyView()
        }
    }

    private var primaryTitle: String {
        switch pairing.hubCheck {
        case .found: OnboardingCopy.string("onboarding.continue")
        case .checking: OnboardingCopy.string("onboarding.hub.checking")
        default: OnboardingCopy.string("onboarding.hub.check")
        }
    }

    private func primary() {
        if case .found = pairing.hubCheck {
            next()
        } else {
            Task { await pairing.checkHub(model: model) }
        }
    }
}

// MARK: 2. Appairage

struct PairStep: View {
    @Bindable var pairing: PairingModel
    let onTarget: (PairingTarget) -> Void

    enum Method { case choose, scan, paste }
    @State private var method: Method
    @State private var scanError: String?
    @FocusState private var linkFocused: Bool

    init(pairing: PairingModel, onTarget: @escaping (PairingTarget) -> Void) {
        self.pairing = pairing
        self.onTarget = onTarget
        #if os(macOS)
            _method = State(initialValue: .paste)
        #else
            _method = State(initialValue: .choose)
        #endif
    }

    var body: some View {
        OnboardingPage(step: 2, title: OnboardingCopy.string("onboarding.pair.title"), detail: detail) {
            switch method {
            case .choose:
                VStack(spacing: Spacing.m) {
                    OptionCard(symbol: "qrcode.viewfinder", title: OnboardingCopy.string("onboarding.pair.scan"),
                               detail: OnboardingCopy.string("onboarding.pair.scan.detail")) { method = .scan }
                    OptionCard(symbol: "doc.on.clipboard", title: OnboardingCopy.string("onboarding.pair.paste"),
                               detail: OnboardingCopy.string("onboarding.pair.paste.detail")) {
                        method = .paste
                        linkFocused = true
                    }
                }
            case .scan:
                scanner
            case .paste:
                pasteForm
            }
        } actions: {
            if method == .paste {
                OnboardingPrimaryButton(
                    title: OnboardingCopy.string("onboarding.continue"),
                    isEnabled: readyTarget != nil
                ) { readyTarget.map(onTarget) }
            }
            #if os(iOS)
                if method != .choose {
                    OnboardingSecondaryButton(title: method == .scan
                        ? OnboardingCopy.string("onboarding.pair.paste")
                        : OnboardingCopy.string("onboarding.pair.scan")) {
                        method = method == .scan ? .paste : .scan
                    }
                }
            #endif
        }
        .animation(HubMotion.spring, value: method)
        .animation(HubMotion.spring, value: pairing.isBareCode)
    }

    private var detail: String {
        #if os(macOS)
            OnboardingCopy.string("onboarding.pair.mac.detail")
        #else
            OnboardingCopy.string("onboarding.pair.ios.detail")
        #endif
    }

    private var readyTarget: PairingTarget? {
        guard case .link(let link) = pairing.reading else { return nil }
        return PairingTarget(link)
    }

    @ViewBuilder private var scanner: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            #if os(iOS)
                QRScanner { payload in
                    guard case .pair(let link) = DeepLink(payload) else {
                        scanError = OnboardingCopy.string("onboarding.pair.invalid")
                        return
                    }
                    guard let target = PairingTarget(link) else {
                        scanError = OnboardingCopy.string("onboarding.error.invalid_host")
                        return
                    }
                    scanError = nil
                    onTarget(target)
                } paste: {
                    method = .paste
                    linkFocused = true
                }
            #endif
            if let scanError {
                SourceBanner(scanError, symbol: "exclamationmark.triangle.fill", tone: .critical)
            }
        }
    }

    private var pasteForm: some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text(OnboardingCopy.string("onboarding.pair.field.link"))
                    .hubSectionHeaderStyle()
                HStack(alignment: .center, spacing: Spacing.s) {
                    TextField(OnboardingCopy.string("onboarding.pair.field.link"), text: $pairing.input,
                              prompt: Text(OnboardingCopy.string("onboarding.pair.field.link.prompt")), axis: .vertical)
                        .textFieldStyle(.plain)
                        .font(.hub.ref(.body))
                        .lineLimit(1...4)
                        .autocorrectionDisabled()
                        #if os(iOS)
                            .textInputAutocapitalization(.never)
                            .keyboardType(.URL)
                        #endif
                        .focused($linkFocused)
                        .submitLabel(.continue)
                        .onSubmit { readyTarget.map(onTarget) }
                    PasteButton(payloadType: String.self) { strings in
                        if let text = strings.first { pairing.input = text }
                    }
                    .labelStyle(.iconOnly)
                    .buttonBorderShape(.capsule)
                    .tint(Color.hub.tint)
                }
                .padding(.horizontal, Spacing.m)
                .padding(.vertical, Spacing.s)
                .frame(minHeight: HubSize.touchTarget)
                .background(Color.hubSecondaryGroupedBackground, in: .rect(cornerRadius: Radius.control, style: .continuous))
            }
            if pairing.isBareCode {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Text(OnboardingCopy.string("onboarding.pair.field.host"))
                        .hubSectionHeaderStyle()
                    TextField(OnboardingCopy.string("onboarding.pair.field.host"), text: $pairing.host,
                              prompt: Text(OnboardingCopy.string("onboarding.pair.field.host.prompt")))
                        .textFieldStyle(.plain)
                        .font(.hub.ref(.body))
                        .autocorrectionDisabled()
                        #if os(iOS)
                            .textInputAutocapitalization(.never)
                            .keyboardType(.URL)
                        #endif
                        .padding(.horizontal, Spacing.m)
                        .frame(minHeight: HubSize.touchTarget)
                        .background(Color.hubSecondaryGroupedBackground, in: .rect(cornerRadius: Radius.control, style: .continuous))
                    Text(OnboardingCopy.string("onboarding.pair.needs_host"))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                }
                .transition(.move(edge: .top).combined(with: .opacity))
            }
            if let problem {
                Label(problem, systemImage: "exclamationmark.circle.fill")
                    .font(.hub.footnote)
                    .foregroundStyle(Color.hub.statusAttentionText)
            }
        }
    }

    private var problem: String? {
        switch pairing.reading {
        case .invalid: return OnboardingCopy.string("onboarding.pair.invalid")
        case .link(let link) where PairingTarget(link) == nil: return OnboardingCopy.string("onboarding.error.invalid_host")
        default: return nil
        }
    }
}

/// A tappable card with a symbol tile, a title, a line and a chevron.
struct OptionCard: View {
    let symbol: String
    let title: String
    let detail: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Spacing.l) {
                SymbolTile(symbol: symbol, size: 44)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(title).font(.hub.cardTitle).foregroundStyle(.primary)
                    Text(detail).font(.hub.rowContext).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Image(systemName: "chevron.forward")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(.tertiary)
                    .accessibilityHidden(true)
            }
            .hubCard()
            .contentShape(.rect(cornerRadius: Radius.card))
        }
        .buttonStyle(.plain)
    }
}

// MARK: Confirmation

struct ConfirmStep: View {
    let target: PairingTarget
    let pairing: PairingModel
    let currentHost: String?
    let confirm: () -> Void
    let other: () -> Void

    var body: some View {
        OnboardingPage(step: 2, title: OnboardingCopy.string("onboarding.confirm.title")) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                serverCard
                if !target.isEncrypted {
                    SourceBanner(OnboardingCopy.string("onboarding.confirm.insecure"), symbol: "lock.open.fill", tone: .caution)
                }
                if let currentHost, !PairingTarget.sameServer(currentHost, target.link.host) {
                    SourceBanner(
                        OnboardingCopy.text("onboarding.confirm.replaces \(PairingTarget.displayHost(of: currentHost))"),
                        symbol: "arrow.triangle.swap", tone: .caution)
                }
                SourceBanner(OnboardingCopy.string("onboarding.confirm.warning"), symbol: "checkmark.shield.fill")
                if case .failed(let message) = pairing.phase {
                    SourceBanner(message, symbol: "exclamationmark.triangle.fill", tone: .critical)
                        .transition(.move(edge: .top).combined(with: .opacity))
                }
                // At accessibility sizes the pinned bar keeps only "Appairer".
                if typeSize.isAccessibilitySize {
                    otherButton.frame(maxWidth: .infinity)
                }
            }
        } actions: {
            OnboardingPrimaryButton(
                title: pairing.phase == .working
                    ? OnboardingCopy.string("onboarding.confirm.working") : OnboardingCopy.string("onboarding.confirm.action"),
                isWorking: pairing.phase == .working,
                action: confirm)
            if !typeSize.isAccessibilitySize { otherButton }
        }
        .animation(HubMotion.spring, value: pairing.phase)
        .sensoryFeedback(.error, trigger: pairing.phase) { _, new in
            if case .failed = new { return true }
            return false
        }
    }

    @Environment(\.dynamicTypeSize) private var typeSize

    private var otherButton: some View {
        OnboardingSecondaryButton(title: OnboardingCopy.string("onboarding.confirm.other"), action: other)
            .disabled(pairing.phase == .working)
    }

    /// The host on one line, smaller type before it ever breaks; wrapped only when even the
    /// smallest size does not fit.
    private var hostName: some View {
        ViewThatFits(in: .horizontal) {
            hostLine(.title3)
            hostLine(.headline)
            hostLine(.subheadline)
            hostLine(.footnote)
            Text(target.displayHost)
                .font(.hub.ref(.footnote, weight: .semibold))
                .fixedSize(horizontal: false, vertical: true)
        }
        .textSelection(.enabled)
    }

    private func hostLine(_ style: Font.TextStyle) -> some View {
        Text(target.displayHost)
            .font(.hub.ref(style, weight: .semibold))
            .lineLimit(1)
            .fixedSize()
    }

    private var serverCard: some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            let layout = typeSize.isAccessibilitySize
                ? AnyLayout(VStackLayout(alignment: .leading, spacing: Spacing.m))
                : AnyLayout(HStackLayout(alignment: .center, spacing: Spacing.l))
            layout {
                SymbolTile(symbol: "server.rack", size: 48)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(OnboardingCopy.string("onboarding.confirm.server"))
                        .hubSectionHeaderStyle()
                    hostName
                    // One line, shrunk then truncated in the middle: wrapped, it broke after
                    // "assistant-" or "https://".
                    Text(target.endpoint)
                        .font(.hub.ref(.caption))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                        .truncationMode(.middle)
                }
            }
            .accessibilityElement(children: .combine)
            Divider()
            VStack(alignment: .leading, spacing: Spacing.s) {
                detailRow(OnboardingCopy.string("onboarding.confirm.code"), value: target.link.code, mono: true)
                detailRow(OnboardingCopy.string("onboarding.confirm.device"), value: PairingModel.deviceName, mono: false)
            }
        }
        .hubCard(radius: Radius.hero, padding: Spacing.xl)
    }

    /// Label and value side by side; stacked and leading-aligned at accessibility sizes, so
    /// every row of the card reads the same way.
    @ViewBuilder
    private func detailRow(_ label: String, value: String, mono: Bool) -> some View {
        let valueFont: Font = mono ? .hub.ref(.subheadline, weight: .medium) : .hub.rowContext
        Group {
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(label).foregroundStyle(.secondary)
                    Text(value).font(valueFont).fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                ViewThatFits(in: .horizontal) {
                    HStack {
                        Text(label).foregroundStyle(.secondary)
                        Spacer(minLength: Spacing.m)
                        Text(value).font(valueFont)
                    }
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        Text(label).foregroundStyle(.secondary)
                        Text(value).font(valueFont)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
        .font(.hub.rowContext)
        .accessibilityElement(children: .combine)
    }
}

/// A link whose host is not an address the app would call.
struct InvalidLinkStep: View {
    let host: String
    let retry: () -> Void

    var body: some View {
        OnboardingPage(step: 2, title: OnboardingCopy.string("onboarding.confirm.title")) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                Text(host)
                    .font(.hub.ref(.body))
                    .foregroundStyle(.secondary)
                    .lineLimit(3)
                    .hubCard()
                SourceBanner(OnboardingCopy.string("onboarding.error.invalid_host"), symbol: "exclamationmark.triangle.fill", tone: .critical)
            }
        } actions: {
            OnboardingPrimaryButton(title: OnboardingCopy.string("onboarding.confirm.other"), action: retry)
        }
    }
}

struct PairedStep: View {
    let host: String
    @State private var appeared = false
    @ScaledMetric(relativeTo: .largeTitle) private var size: CGFloat = 72

    var body: some View {
        VStack(spacing: Spacing.l) {
            Image(systemName: "checkmark.circle.fill")
                .font(.system(size: size, weight: .medium))
                .symbolRenderingMode(.hierarchical)
                .foregroundStyle(Color.hub.statusOk)
                .symbolEffect(.bounce, value: appeared)
                .accessibilityHidden(true)
            Text(OnboardingCopy.string("onboarding.done.title"))
                .font(.hub.rootTitle(rounded: false))
            Text(OnboardingCopy.text("onboarding.done.detail \(host)"))
                .font(.hub.body)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .padding(Spacing.xl)
        .frame(maxWidth: 480)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .accessibilityElement(children: .combine)
        .sensoryFeedback(.success, trigger: appeared)
        .onAppear { appeared = true }
    }
}

// MARK: 3. Autorisations

struct PermissionsStep: View {
    let next: () -> Void
    @Environment(AppModel.self) private var model
    @State private var notifications: PermissionState = .unasked
    @State private var alarms: PermissionState = .unasked

    var body: some View {
        OnboardingPage(step: 3, title: OnboardingCopy.string("onboarding.permissions.title"),
                       detail: OnboardingCopy.string("onboarding.permissions.detail")) {
            VStack(spacing: Spacing.m) {
                PermissionRow(
                    symbol: "bell.badge.fill", tint: .hub.domainReminders,
                    title: OnboardingCopy.string("onboarding.permissions.notifications"),
                    reason: OnboardingCopy.string("onboarding.permissions.notifications.reason"),
                    state: notifications
                ) {
                    notifications = .asking
                    notifications = await model.notifications.requestAuthorization() ? .allowed : .later
                }
                #if os(iOS)
                    PermissionRow(
                        symbol: "alarm.fill", tint: .hub.timerAlarm,
                        title: OnboardingCopy.string("onboarding.permissions.alarms"),
                        reason: OnboardingCopy.string("onboarding.permissions.alarms.reason"),
                        state: alarms
                    ) {
                        alarms = .asking
                        alarms = await model.timers.requestAlarmAuthorization() ? .allowed : .later
                    }
                #endif
            }
        } actions: {
            OnboardingPrimaryButton(title: OnboardingCopy.string("onboarding.continue"), action: next)
        }
    }
}

enum PermissionState: Equatable {
    case unasked, asking, allowed, later
}

struct PermissionRow: View {
    let symbol: String
    let tint: Color
    let title: String
    let reason: String
    let state: PermissionState
    let ask: () async -> Void
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: Spacing.m))
            : AnyLayout(HStackLayout(alignment: .center, spacing: Spacing.l))
        layout {
            HStack(alignment: .top, spacing: Spacing.l) {
                SymbolTile(symbol: symbol, tint: tint)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(title).font(.hub.cardTitle)
                    Text(reason).font(.hub.rowContext).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .accessibilityElement(children: .combine)
            trailing
        }
        .hubCard()
        .animation(HubMotion.spring, value: state)
    }

    @ViewBuilder private var trailing: some View {
        switch state {
        case .unasked, .asking:
            Button {
                Task { await ask() }
            } label: {
                Text(OnboardingCopy.string("onboarding.permissions.allow"))
                    .font(.subheadline.weight(.semibold))
            }
            .buttonStyle(.bordered)
            .buttonBorderShape(.capsule)
            .tint(Color.hub.tint)
            .disabled(state == .asking)
            .accessibilityHint(title)
        case .allowed:
            Label(OnboardingCopy.string("onboarding.permissions.allowed"), systemImage: "checkmark.circle.fill")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Color.hub.statusOkText)
                .transition(.scale.combined(with: .opacity))
        case .later:
            Text(OnboardingCopy.string("onboarding.permissions.later"))
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
    }
}

// MARK: Par quoi commencer ?

struct StartStep: View {
    let start: (Scope) -> Void
    @Environment(AppModel.self) private var model
    @State private var choice: Scope = .all

    var body: some View {
        OnboardingPage(step: 3, title: OnboardingCopy.string("onboarding.start.title"),
                       detail: OnboardingCopy.string("onboarding.start.detail")) {
            VStack(spacing: Spacing.m) {
                ForEach(Scope.allCases, id: \.self) { scope in
                    ScopeChoice(scope: scope, isSelected: choice == scope) { choice = scope }
                }
            }
        } actions: {
            OnboardingPrimaryButton(title: OnboardingCopy.string("onboarding.start.action")) { start(choice) }
        }
        .sensoryFeedback(.selection, trigger: choice)
        .onAppear { choice = model.scope }
    }
}

struct ScopeChoice: View {
    let scope: Scope
    let isSelected: Bool
    let select: () -> Void

    var body: some View {
        Button(action: select) {
            HStack(spacing: Spacing.l) {
                SymbolTile(symbol: symbol, tint: tint)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(name).font(.hub.cardTitle).foregroundStyle(.primary)
                    Text(OnboardingCopy.string("onboarding.scope.\(scope.rawValue).detail"))
                        .font(.hub.rowContext).foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Image(systemName: isSelected ? "checkmark.circle.fill" : "circle")
                    .font(.title3)
                    .foregroundStyle(isSelected ? AnyShapeStyle(Color.hub.tint) : AnyShapeStyle(.tertiary))
                    .contentTransition(.symbolEffect(.replace))
                    .accessibilityHidden(true)
            }
            .hubCard()
            .overlay {
                RoundedRectangle.hub(Radius.card)
                    .strokeBorder(Color.hub.tint, lineWidth: isSelected ? 2 : 0)
            }
            .contentShape(.rect(cornerRadius: Radius.card))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? [.isSelected, .isButton] : .isButton)
    }

    private var name: String {
        switch scope {
        case .all: ScopeKind.all.name
        case .pro: ScopeKind.pro.name
        case .perso: ScopeKind.perso.name
        }
    }

    private var symbol: String {
        switch scope {
        case .all: "square.grid.2x2"
        case .pro: "chevron.left.forwardslash.chevron.right"
        case .perso: "house"
        }
    }

    private var tint: Color {
        scope == .perso ? .hub.domainSport : .hub.tint
    }
}
