import HubCore
import HubDesign
import SwiftUI

// Pieces the Dev details share: the state card, sections, CI checks, change lines.

/// The few sizes of the Dev screens that `HubDesign` has no token for, named once.
enum DevMetrics {
    /// The state card's accent bar, on its leading edge.
    static let accentWidth: CGFloat = Spacing.xs
    /// The bar beside someone else's quoted words.
    static let quoteBarWidth: CGFloat = 3
    /// A running pipeline's bar.
    static let progressHeight: CGFloat = 3
    /// The share of the bar the sweeping segment covers.
    static let progressSegment: CGFloat = 0.32
    static let progressPeriod: Double = 1.8
    static let progressTrackOpacity: Double = 0.1
    /// Where the segment rests under Reduce Motion.
    static let progressRest: Double = 0.3
    static let quoteOpacity: Double = 0.85
    /// The tint behind a job's failed step.
    static let failedStepOpacity: Double = 0.1
    /// The tint behind an added or removed line of a diff.
    static let diffLineOpacity: Double = 0.12
    /// The letter spacing of `hubSectionHeaderStyle()`.
    static let headerTracking: CGFloat = 0.5
    /// From this width the PR detail puts Nouveautés and CI side by side (DESIGN §3.3).
    static let twoColumnDetail: CGFloat = 900
    /// The Mac's sheets.
    static let sheetWidth: CGFloat = 420
    static let sheetHeight: CGFloat = 360
    static let shortSheetHeight: CGFloat = 260
    static let delegateSheetWidth: CGFloat = 520
    static let delegateSheetHeight: CGFloat = 620
}

/// The largest text of a detail (DESIGN §6.3): "CI à réparer." with its status glyph, then the
/// lines that apply (conflict, ack, park), each with its own action.
struct StateCard<Extra: View>: View {
    let status: ItemStatus
    let sentence: String
    var asLastSeen: Bool
    let extra: Extra
    @ScaledMetric(relativeTo: .title2) private var glyphLift: CGFloat = 4

    init(status: ItemStatus, sentence: String, asLastSeen: Bool = false, @ViewBuilder extra: () -> Extra) {
        self.status = status
        self.sentence = sentence
        self.asLastSeen = asLastSeen
        self.extra = extra()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            HStack(alignment: .top, spacing: Spacing.m) {
                StatusGlyph(status, asLastSeen: asLastSeen)
                    .padding(.top, glyphLift)
                Text(sentence)
                    .font(.hub.stateSentence)
                    .fixedSize(horizontal: false, vertical: true)
                    .contentTransition(.opacity)
            }
            .accessibilityElement(children: .combine)
            extra
        }
        .padding(Spacing.cardPadding)
        .padding(.leading, hasAccent ? Spacing.xxs : 0)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background {
            ZStack(alignment: .leading) {
                Color.hubSecondaryGroupedBackground
                if hasAccent {
                    Rectangle().fill(status.color).frame(width: DevMetrics.accentWidth)
                }
            }
            .clipShape(.rect(cornerRadius: Radius.card, style: .continuous))
            .accessibilityHidden(true)
        }
    }

    /// Quiet states keep a plain card: the accent is for what moves.
    private var hasAccent: Bool {
        !(status == .quiet || status == .parked || status == .acknowledged) && !asLastSeen
    }
}

extension StateCard where Extra == EmptyView {
    init(status: ItemStatus, sentence: String, asLastSeen: Bool = false) {
        self.init(status: status, sentence: sentence, asLastSeen: asLastSeen) { EmptyView() }
    }
}

/// One line under the state sentence: "Acquittée jusqu'au 2 déc." with "Réactiver".
struct StateLine: View {
    let symbol: String
    let text: String
    var actionTitle: String?
    var action: (() -> Void)?

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                label
                Spacer(minLength: Spacing.s)
                button
            }
            VStack(alignment: .leading, spacing: Spacing.xs) {
                label
                button
            }
        }
    }

    private var label: some View {
        Label {
            Text(text).fixedSize(horizontal: false, vertical: true)
        } icon: {
            Image(systemName: symbol).foregroundStyle(.secondary)
        }
        .font(.subheadline)
        .foregroundStyle(.secondary)
    }

    @ViewBuilder private var button: some View {
        if let actionTitle, let action {
            Button(actionTitle, action: action)
                .font(.subheadline.weight(.semibold))
                .buttonStyle(.borderless)
                .tint(Color.hub.tint)
                .hubTouchTarget(width: false)
        }
    }
}

/// A titled block of a detail: section header style over a card.
struct DetailSection<Content: View, Accessory: View>: View {
    let title: String
    var count: Int?
    @ViewBuilder var accessory: Accessory
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            HStack(alignment: .firstTextBaseline) {
                Text(count.map { "\(title) (\($0))" } ?? title)
                    .hubSectionHeaderStyle()
                    .accessibilityAddTraits(.isHeader)
                Spacer()
                accessory
            }
            .padding(.horizontal, Spacing.xs)
            VStack(alignment: .leading, spacing: 0) {
                content
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.hubSecondaryGroupedBackground, in: .rect(cornerRadius: Radius.card, style: .continuous))
        }
    }
}

extension DetailSection where Accessory == EmptyView {
    init(_ title: String, count: Int? = nil, @ViewBuilder content: () -> Content) {
        self.init(title: title, count: count, accessory: { EmptyView() }, content: content)
    }
}

/// Rows inside a `DetailSection` card, with inset separators.
struct CardRows<Item: Identifiable, Row: View>: View {
    let items: [Item]
    @ViewBuilder let row: (Item) -> Row

    var body: some View {
        ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
            if index > 0 {
                Divider().padding(.leading, Spacing.cardPadding + HubSize.statusGlyph + Spacing.m)
            }
            row(item)
                .padding(.horizontal, Spacing.cardPadding)
                .padding(.vertical, Spacing.m)
        }
    }
}

/// A CI check (DESIGN §6.3): mark, name in monospaced, "requise" or "optionnelle", then
/// "Relancer" or the log link.
struct CheckRow: View {
    let check: Check
    /// The host lets the app rerun checks (GitHub, not Azure DevOps).
    var canRerun: Bool
    var isOffline: Bool
    /// The row opens "Étapes en échec".
    var opensSteps: Bool
    var rerun: () -> Void
    var open: (URL) -> Void

    var body: some View {
        HStack(alignment: .center, spacing: Spacing.m) {
            Image(systemName: Self.symbol(check.state))
                .symbolRenderingMode(.monochrome)
                .font(.body.weight(.semibold))
                .foregroundStyle(Self.color(check.state))
                .frame(width: HubSize.statusGlyph)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(check.name)
                    .font(.hub.ref(.subheadline, weight: .medium))
                    .lineLimit(1)
                    .truncationMode(.middle)
                Text("\(DevCopy.check(check.state)) · \(check.required ? DevCopy.string("dev.check.required") : DevCopy.string("dev.check.optional"))")
                    .font(.footnote)
                    .foregroundStyle(check.state == .failed || check.state == .broken ? Color.hub.statusAttentionText : .secondary)
                if showsRerun && isOffline {
                    Text(CommonCopy.unavailableOffline)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityHint(opensSteps ? DevCopy.string("dev.check.steps_hint") : "")
            Spacer(minLength: Spacing.s)
            if showsRerun {
                Button(DevCopy.string("dev.action.rerun"), systemImage: "arrow.clockwise", action: rerun)
                    .labelStyle(.titleOnly)
                    .font(.subheadline.weight(.semibold))
                    .buttonStyle(.bordered)
                    .buttonBorderShape(.capsule)
                    .controlSize(.small)
                    .tint(Color.hub.tint)
                    .disabled(isOffline)
                    .accessibilityLabel(DevCopy.string("dev.check.rerun_label \(check.name)"))
            } else if !opensSteps, let link = check.link.flatMap(URL.init(string:)),
                      link.scheme?.lowercased() == "https" {
                Button {
                    open(link)
                } label: {
                    Image(systemName: "arrow.up.forward.square")
                        .font(.body)
                        .hubTouchTarget()
                }
                .buttonStyle(.borderless)
                .tint(Color.hub.tint)
                .accessibilityLabel(DevCopy.string("dev.check.open_label \(check.name)"))
            }
            if opensSteps {
                Image(systemName: "chevron.forward")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(.secondary)
                    .accessibilityHidden(true)
            }
        }
        .contentShape(.rect)
    }

    private var showsRerun: Bool { canRerun && check.canRerun }

    static func symbol(_ state: CheckState) -> String {
        switch state {
        case .passed: "checkmark.circle.fill"
        case .failed, .broken: "xmark.circle.fill"
        case .running: "arrow.triangle.2.circlepath"
        case .skipped: "minus.circle"
        case .queued: "circle.dotted"
        case .expired: "clock.badge.exclamationmark"
        case .unknown: "questionmark.circle"
        }
    }

    static func color(_ state: CheckState) -> Color {
        switch state {
        case .passed: .hub.statusOk
        case .failed, .broken: .hub.statusAttention
        case .running, .queued: .hub.statusPendingText
        case .expired: .hub.statusPendingText
        case .skipped, .unknown: .secondary
        }
    }
}

/// A line of "Nouveautés": symbol, who or what, the file, and someone else's words quoted
/// as plain text (DESIGN §6.3).
struct ChangeRow: View {
    let line: ChangeLine

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
            Image(systemName: line.symbol)
                .font(.subheadline.weight(.medium))
                .foregroundStyle(.secondary)
                .frame(width: HubSize.statusGlyph)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xs) {
                HStack(alignment: .firstTextBaseline, spacing: Spacing.xs) {
                    Text(line.headline)
                        .font(.subheadline.weight(line.kind == .comment ? .semibold : .regular))
                    if line.isBot {
                        Text(DevCopy.string("dev.change.bot"))
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                }
                if let file = line.file {
                    Text(file)
                        .font(.hub.ref(.footnote))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
                if let detail = line.detail {
                    Text(detail)
                        .font(.hub.ref(.footnote))
                        .foregroundStyle(.secondary)
                        .textSelection(.enabled)
                }
                if let quote = line.quote {
                    QuotedText(quote)
                }
            }
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Someone else's words: plain text behind a quote bar, selectable, never markdown or links.
struct QuotedText: View {
    let text: String

    init(_ text: String) {
        self.text = text
    }

    var body: some View {
        Text(verbatim: text)
            .font(.subheadline)
            .foregroundStyle(.primary.opacity(DevMetrics.quoteOpacity))
            .textSelection(.enabled)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.leading, Spacing.m)
            .overlay(alignment: .leading) {
                Capsule().fill(.quaternary).frame(width: DevMetrics.quoteBarWidth)
            }
            .padding(.top, Spacing.xxs)
    }
}

/// "Infos": a label and its value on one line, stacking at accessibility sizes.
struct InfoRow: View {
    let label: String
    let value: String
    var monospaced = false

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                Text(label).foregroundStyle(.secondary)
                Spacer(minLength: Spacing.m)
                valueText.multilineTextAlignment(.trailing)
            }
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(label).foregroundStyle(.secondary)
                valueText
            }
        }
        .font(.subheadline)
        .accessibilityElement(children: .combine)
    }

    private var valueText: some View {
        Text(verbatim: value)
            .font(monospaced ? .hub.ref(.subheadline) : .subheadline)
            .lineLimit(2)
            .truncationMode(.middle)
            .textSelection(.enabled)
    }
}

/// "Azure DevOps", "GitLab" or "GitHub" beside a title.
struct HostCapsule: View {
    let host: DevHost

    var body: some View {
        Chip(DevCopy.host(host), symbol: ReposCopy.symbol(host), tone: .neutral, size: .small)
    }
}

/// A running pipeline's bar: a segment that sweeps, still under Reduce Motion.
struct IndeterminateBar: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 30, paused: reduceMotion)) { context in
            let period = DevMetrics.progressPeriod
            let phase = reduceMotion
                ? DevMetrics.progressRest
                : context.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: period) / period
            GeometryReader { proxy in
                let width = proxy.size.width
                let segment = width * DevMetrics.progressSegment
                Capsule().fill(Color.primary.opacity(DevMetrics.progressTrackOpacity))
                    .overlay(alignment: .leading) {
                        Capsule()
                            .fill(Color.hub.statusPending)
                            .frame(width: segment)
                            .offset(x: (width + segment) * phase - segment)
                    }
                    .clipShape(.capsule)
            }
        }
        .frame(height: DevMetrics.progressHeight)
        .accessibilityHidden(true)
    }
}

extension View {
    /// The one primary action of a bar or a sheet, in the app's tint (the only colour on
    /// controls, DESIGN §12.1).
    /// On the Mac the plain toolbar style: the prominent one draws its title white on white in
    /// a window that is not key; a sheet's confirm button is the default button there anyway.
    @ViewBuilder
    func devProminent() -> some View {
        #if os(macOS)
        tint(Color.hub.tint)
        #else
        buttonStyle(.borderedProminent).tint(Color.hub.tint)
        #endif
    }

    /// "Annuler" and the confirm button of a sheet: their words on the Mac, as a sheet's
    /// buttons read there; title and symbol on iPhone, for the Duo's side strip.
    @ViewBuilder
    func devSheetButton() -> some View {
        #if os(macOS)
        labelStyle(.titleOnly)
        #else
        self
        #endif
    }
}

/// The primary button of a detail's action bar: title and symbol while the bar runs
/// horizontally, the symbol alone in the folded Duo's side strip.
struct DevBarButton: View {
    let title: String
    let systemImage: String
    let action: () -> Void

    init(_ title: String, systemImage: String, action: @escaping () -> Void) {
        self.title = title
        self.systemImage = systemImage
        self.action = action
    }

    var body: some View {
        Button(action: action) { HubBarLabel(title, systemImage: systemImage) }
    }
}

/// The scrolling column of a detail: reading width, card spacing, the Mac's wider margin.
struct DetailColumn<Content: View>: View {
    @ViewBuilder var content: Content

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.section) {
                content
            }
            .padding(.horizontal, margin)
            .padding(.vertical, Spacing.l)
            .hubReadingWidth()
        }
        .background(Color.hubGroupedBackground)
    }

    private var margin: CGFloat {
        #if os(macOS)
        Spacing.macDetailMargin
        #else
        Spacing.screenMargin
        #endif
    }
}

/// The header of a detail: kicker line (ref, host), title, branches.
struct DetailHeader<Chips: View>: View {
    let title: String
    var titleLanguage: Locale.Language? = .init(identifier: "en")
    var subtitle: String?
    var subtitleMonospaced = true
    @ViewBuilder var chips: Chips

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(title)
                .font(.title2.weight(.semibold))
                .typesettingLanguage(titleLanguage.map { .explicit($0) } ?? .automatic)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
                .accessibilityAddTraits(.isHeader)
            if let subtitle {
                Text(subtitle)
                    .font(subtitleMonospaced ? .hub.ref(.subheadline) : .subheadline)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                    .textSelection(.enabled)
            }
            FlowLayout(spacing: Spacing.xs, lineSpacing: Spacing.xs) {
                chips
            }
        }
        .padding(.horizontal, Spacing.xs)
    }
}

/// The detail of an id the list does not hold: not loaded yet, or gone (closed on a computer).
/// It loads `/dev` again; when the item is still missing it leaves the detail (the Mac clears
/// the list's selection, the iPhone pops) and says so in a toast (DESIGN §10). The
/// "Introuvable" state only stays where there is nothing to go back to.
struct DevMissingItem: View {
    let route: Route
    let exists: @MainActor (DevStore) async -> Bool

    @Environment(DevStore.self) private var store
    @Environment(Router.self) private var router
    @Environment(ToastCenter.self) private var toasts
    @Environment(\.dismiss) private var dismiss
    @State private var isMissing = false

    var body: some View {
        Group {
            if isMissing {
                EmptyState(
                    ErrorCopy.message(for: .notFound), symbol: "questionmark.folder", placement: .center,
                    actionTitle: CommonCopy.retry, actionSymbol: "arrow.clockwise", action: { Task { await check() } })
            } else {
                VStack(alignment: .leading, spacing: Spacing.m) {
                    ForEach(0..<4, id: \.self) { SkeletonRow(seed: $0) }
                }
                .padding(Spacing.screenMargin)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
            }
        }
        .task(id: route) { await check() }
    }

    private func check() async {
        isMissing = false
        await store.refresh()
        let found = await exists(store)
        guard !Task.isCancelled, !found else { return }
        // A failed load is not a 404: the list's banner tells it, the detail offers to retry.
        guard store.state.error == nil else {
            isMissing = true
            return
        }
        toasts.show(ToastItem(ErrorCopy.message(for: .notFound), symbol: "questionmark.folder"))
        #if os(macOS)
        if router.detail == route {
            router.closeDevDetail(route)
            return
        }
        #else
        if router.stack.last == route {
            dismiss()
            return
        }
        #endif
        isMissing = true
    }
}
