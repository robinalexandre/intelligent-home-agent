import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI

extension SettingsRoute.Section {
    var symbol: String {
        switch self {
        case .spaces: "square.split.2x1.fill"
        case .features: "switch.2"
        case .accounts: "at"
        case .notifications: "bell.badge.fill"
        case .workout: "figure.strengthtraining.traditional"
        case .meals: "fork.knife"
        case .health: "heart.fill"
        case .sessions: "text.bubble.fill"
        case .assistant: "sparkles"
        case .security: "lock.fill"
        case .devices: "laptopcomputer.and.iphone"
        case .data: "externaldrive.fill"
        case .appearance: "circle.lefthalf.filled"
        case .updates: "arrow.down.circle.fill"
        case .about: "info"
        }
    }

    var tileColor: Color {
        switch self {
        case .spaces: .hub.tint
        case .features: .teal
        case .accounts: .cyan
        case .notifications: .hub.statusAttention
        case .workout: .hub.domainSport
        case .meals: .hub.domainMeals
        case .health: .pink
        case .sessions: .hub.domainHandoffs
        case .assistant: .indigo
        case .security: .hub.statusOk
        case .devices: .hub.domainReminders
        case .data: .hub.statusPending
        case .appearance: .blue
        case .updates: .mint
        case .about: .gray
        }
    }

    /// The root's groups, as in the system's own Settings: what the app shows, the accounts the
    /// assistant reads, what it does for Perso, what the assistant does by herself, what keeps it
    /// safe, and the rest.
    static var groups: [[Self]] {
        [
            [.spaces, .features, .notifications, .appearance], [.accounts], [.workout, .meals, .health, .sessions], [.assistant],
            [.security, .devices, .data], [.updates, .about],
        ]
    }

    /// The groups without the sections of a feature the hub does not serve (turned off there).
    /// `health`: Santé is on this device and the hub takes it (iPhone and iPad only).
    @MainActor static func groups(offered capabilities: HubCapabilities, health: Bool = false) -> [[Self]] {
        groups
            .map { group in
                group.filter { section in
                    if section == .health { return health }
                    if section == .assistant {
                        return capabilities.offers(Place.assistant) || capabilities.offers(.mainChannels)
                    }
                    if section == .updates { return capabilities.offersUpdates }
                    return section.feature.map(capabilities.offers) ?? true
                }
            }
            .filter { !$0.isEmpty }
    }

}

/// The rounded colour tile with a white symbol that leads every row of the root, as in the
/// system's Settings. Scales with the text size.
struct SettingsIcon: View {
    let symbol: String
    let color: Color
    @ScaledMetric(relativeTo: .body) private var side: CGFloat = 29

    init(_ section: SettingsRoute.Section, side: CGFloat = 29) {
        symbol = section.symbol
        color = section.tileColor
        _side = ScaledMetric(wrappedValue: side, relativeTo: .body)
    }

    init(symbol: String, color: Color, side: CGFloat = 29) {
        self.symbol = symbol
        self.color = color
        _side = ScaledMetric(wrappedValue: side, relativeTo: .body)
    }

    var body: some View {
        Image(systemName: symbol)
            .font(.system(size: side * 0.55, weight: .semibold))
            .symbolRenderingMode(.monochrome)
            .foregroundStyle(.white)
            .frame(width: side, height: side)
            .background(color.gradient, in: .rect(cornerRadius: side * 0.26, style: .continuous))
            .accessibilityHidden(true)
    }
}

/// A row with a leading tile, a title and an optional trailing value.
struct SettingsTileLabel: View {
    let title: String
    let section: SettingsRoute.Section
    var value: String?
    var valueTone: Color = .secondary
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        HStack(spacing: Spacing.m) {
            SettingsIcon(section)
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    title(Text(title))
                    if let value { valueText(value) }
                }
                Spacer(minLength: 0)
            } else {
                title(Text(title))
                Spacer(minLength: Spacing.s)
                if let value { valueText(value).lineLimit(1) }
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func title(_ text: Text) -> some View {
        text.font(.hub.rowTitle).foregroundStyle(.primary)
    }

    private func valueText(_ value: String) -> some View {
        Text(value).font(.hub.rowContext).foregroundStyle(valueTone)
    }
}

/// A read-only line: a title and its value, the value selectable.
struct SettingsValueRow: View {
    let title: String
    let value: String

    var body: some View {
        LabeledContent(title) {
            Text(value)
                .font(.hub.body)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.trailing)
                .textSelection(.enabled)
        }
    }
}

/// The footer line under a group, in the system's style.
struct SettingsFooter: View {
    let text: String

    init(_ text: String) {
        self.text = text
    }

    var body: some View {
        Text(text)
            .font(.hub.footnote)
            .foregroundStyle(.secondary)
    }
}

/// What a section shows while its server value is not there: skeleton rows the first time, a
/// short failure with "Réessayer" when it failed with nothing kept.
struct SettingsLoadState<Value: Sendable>: View {
    let state: Loadable<Value>
    var rows = 2
    let retry: @MainActor () -> Void

    var body: some View {
        switch state {
        case .empty:
            ForEach(0..<rows, id: \.self) { index in
                SkeletonRow(seed: index, density: .compact)
                    .shimmering()
            }
        case .failed(let error, nil):
            SettingsErrorRow(error: error, retry: retry)
        default:
            EmptyView()
        }
    }
}

/// A failure inside a form: the message of DESIGN §10 and, when it helps, "Réessayer".
struct SettingsErrorRow: View {
    let error: APIError
    var lastSync: Date?
    let retry: @MainActor () -> Void

    var body: some View {
        let errorCase = error.settingsErrorCase(lastSync: lastSync)
        HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
            SettingsGlyphColumn {
                Image(systemName: ErrorCopy.symbol(for: errorCase))
                    .foregroundStyle(Color.hub.statusPending)
            }
            .accessibilityHidden(true)
            Text(ErrorCopy.message(for: errorCase))
                .font(.hub.rowContext)
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, alignment: .leading)
            if ErrorCopy.isRetryable(errorCase) {
                Button(CommonCopy.retry, action: retry)
                    .font(.hub.rowContext.weight(.semibold))
                    .buttonStyle(.borderless)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

/// A short status line inside a group: a coloured symbol and a sentence, e.g. "Les
/// notifications sont coupées pour Lineup".
struct SettingsNotice: View {
    let symbol: String
    let tone: Color
    let text: String
    var action: (title: String, perform: @MainActor () -> Void)?

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
            SettingsGlyphColumn {
                Image(systemName: symbol)
                    .foregroundStyle(tone)
            }
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(text)
                    .font(.hub.rowContext)
                    .foregroundStyle(.primary)
                if let action {
                    Button(action.title, action: action.perform)
                        .font(.hub.rowContext.weight(.semibold))
                        .buttonStyle(.borderless)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.vertical, Spacing.xxs)
    }
}

/// The leading symbol's column, one width for every row of Réglages, so the titles of a group
/// start at the same place whatever the symbol. Scales with the text size.
struct SettingsGlyphColumn<Content: View>: View {
    @ScaledMetric(relativeTo: .body) private var width: CGFloat = 28
    let content: Content

    init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    var body: some View {
        content.frame(width: width)
    }
}

/// Labels of Réglages: the symbol in the shared column, the title beside it on its first
/// line, and wrapped lines staying beside the symbol, not under it.
struct SettingsRowLabelStyle: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
            SettingsGlyphColumn { configuration.icon }
            configuration.title
                .alignmentGuide(.listRowSeparatorLeading) { $0[.leading] }
        }
    }
}

extension View {
    /// The form style of every section: inset grouped on iPhone, grouped on Mac, with the
    /// labels' symbols in one column.
    func settingsForm() -> some View {
        #if os(macOS)
        formStyle(.grouped)
            .labelStyle(SettingsRowLabelStyle())
        #else
        labelStyle(SettingsRowLabelStyle())
        #endif
    }
}
