import HubAPI
import HubCore
import HubDesign
import Observation
import SwiftUI

/// Veilles (docs/hub-api.md §26): searches and prices the user follows across sites. The list
/// says where each one stands; a watch opens on its offers, grouped across sites, cheapest first,
/// with the best price's history. Offers are the sites' words: plain text, and links that open
/// in the browser. A watch only collects and tells; nothing here buys or contacts anyone.
struct WatchesRootView: View {
    let route: WatchesRoute

    var body: some View {
        switch route {
        case .list: WatchesListScreen()
        case .detail(let id): WatchDetailScreen(id: id)
        }
    }
}

/// A change made on one screen that the other must read again: the detail paused or deleted a
/// watch, the list made one.
@MainActor @Observable
final class WatchesChanges {
    static let shared = WatchesChanges()
    private(set) var version = 0

    func changed() { version += 1 }
}

struct WatchesListScreen: View {
    @Environment(AppModel.self) private var model
    @State private var page: WatchesPage?
    @State private var loaded = false
    @State private var error: APIError?
    @State private var creating = false
    private let changes = WatchesChanges.shared

    var body: some View {
        Form {
            if let error {
                Section {
                    AssistantErrorRow(error: error, off: WatchesCopy.string("watches.off")) {
                        self.error = nil
                        Task { await load() }
                    }
                }
            }
            if !loaded && error == nil {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
            if let page {
                if page.watches.isEmpty {
                    Section {
                        VStack(alignment: .leading, spacing: Spacing.xs) {
                            Text(WatchesCopy.string("watches.empty.title"))
                                .font(.hub.rowTitle.weight(.semibold))
                            Text(WatchesCopy.string("watches.empty.text"))
                                .font(.hub.rowContext)
                                .foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .padding(.vertical, Spacing.xxs)
                        Button(WatchesCopy.string("watches.new"), systemImage: "plus") { creating = true }
                    }
                } else {
                    Section {
                        ForEach(page.watches) { watch in
                            PaneLink(value: Route.watches(.detail(id: watch.id))) { WatchRow(watch: watch) }
                        }
                    } footer: {
                        SettingsFooter(WatchesCopy.string("watches.list.footer"))
                    }
                }
            }
        }
        .settingsForm()
        .navigationTitle(Place.watches.title)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.automatic)
        #endif
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button(WatchesCopy.string("watches.new"), systemImage: "plus") { creating = true }
                    .disabled(page.map { $0.watches.count >= $0.limits.watches } ?? true)
            }
        }
        .task(id: changes.version) { await load() }
        .refreshable { await load() }
        .sheet(isPresented: $creating) {
            NavigationStack {
                WatchFormView(watch: nil, sites: page?.sites ?? []) { made in
                    changes.changed()
                    model.router.open(.watches(.detail(id: made.id)))
                }
            }
        }
    }

    private func load() async {
        do throws(APIError) {
            page = try await model.repository.client.send(Routes.Watches.list())
            error = nil
        } catch {
            self.error = error
        }
        loaded = true
    }
}

/// A watch in the list: its name, the best price now and how it moved since the last look, how
/// many offers are new, and a line when it waits for something.
private struct WatchRow: View {
    let watch: WatchSummary

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            Image(systemName: WatchesCopy.kindSymbol(watch.kind))
                .foregroundStyle(Color.hub.tint)
                .frame(width: Spacing.l)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                HStack(alignment: .firstTextBaseline) {
                    Text(watch.name)
                        .font(watch.newCount > 0 ? .hub.rowTitleUnread : .hub.rowTitle)
                        .foregroundStyle(watch.paused ? .secondary : .primary)
                        .lineLimit(2)
                    Spacer(minLength: Spacing.s)
                    if watch.best != nil {
                        Text(WatchesCopy.price(watch.best))
                            .font(.hub.rowTitle.monospacedDigit().weight(.semibold))
                            .foregroundStyle(watch.paused ? .secondary : .primary)
                    }
                }
                if let line = detailLine {
                    Text(line)
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                        .lineLimit(2)
                }
                if let status = WatchesCopy.status(watch.status) {
                    Label(status, systemImage: WatchesCopy.statusSymbol(watch.status))
                        .font(.footnote)
                        .foregroundStyle(watch.status == .paused ? Color.secondary : Color.hub.statusPendingText)
                }
            }
        }
        .padding(.vertical, Spacing.xxs)
        .accessibilityElement(children: .combine)
    }

    private var detailLine: String? {
        var parts: [String] = []
        if let change = WatchesCopy.change(watch.change, currency: watch.best?.currency ?? "") { parts.append(change) }
        if watch.newCount > 0 { parts.append(WatchesCopy.string("watches.row.new \(watch.newCount)")) }
        if watch.offerCount > 0 {
            parts.append(WatchesCopy.string("watches.row.offers \(watch.offerCount)"))
        } else if watch.status != .pending {
            parts.append(WatchesCopy.string("watches.row.none"))
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }
}

struct WatchDetailScreen: View {
    let id: String
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    @State private var watch: WatchDetail?
    @State private var sites: [WatchCatalogSite] = []
    @State private var error: APIError?
    @State private var editing = false
    @State private var deleting = false
    @State private var working = false
    @State private var gone = false

    var body: some View {
        Form {
            if let error {
                Section {
                    AssistantErrorRow(error: error, off: WatchesCopy.string("watches.off")) {
                        self.error = nil
                        Task { await load() }
                    }
                }
            }
            if gone {
                Section { Text(WatchesCopy.string("watches.deleted")).foregroundStyle(.secondary) }
            } else if let watch {
                headerSection(watch)
                if watch.groups.isEmpty {
                    Section {
                        Text(WatchesCopy.string(watch.summary.status == .pending ? "watches.detail.pending" : "watches.detail.none"))
                            .font(.hub.rowContext)
                            .foregroundStyle(.secondary)
                    } header: {
                        Text(WatchesCopy.string("watches.detail.offers"))
                    }
                } else {
                    ForEach(Array(watch.groups.enumerated()), id: \.element.id) { index, group in
                        WatchGroupSection(group: group, isFirst: index == 0, open: { openURL($0) })
                    }
                }
                sitesSection(watch)
                rulesSection(watch)
            } else if error == nil {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
        }
        .settingsForm()
        .navigationTitle(watch?.summary.name ?? Place.watches.title)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar { if let watch, !gone { toolbar(watch) } }
        .task(id: id) {
            await load()
            await markSeen()
        }
        .refreshable { await load() }
        .sheet(isPresented: $editing) {
            if let watch {
                NavigationStack {
                    WatchFormView(watch: watch, sites: sites) { saved in
                        self.watch = saved
                        WatchesChanges.shared.changed()
                    }
                }
            }
        }
        .confirmationDialog(WatchesCopy.string("watches.delete.title"), isPresented: $deleting, titleVisibility: .visible) {
            Button(CommonCopy.delete, role: .destructive) { Task { await delete() } }
            Button(CommonCopy.cancel, role: .cancel) {}
        } message: {
            Text(WatchesCopy.string("watches.delete.message \(watch?.summary.name ?? "")"))
        }
    }

    // MARK: Sections

    private func headerSection(_ watch: WatchDetail) -> some View {
        Section {
            VStack(alignment: .leading, spacing: Spacing.s) {
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(WatchesCopy.string("watches.detail.best"))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                    HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                        Text(WatchesCopy.price(watch.summary.best))
                            .font(.largeTitle.weight(.semibold).monospacedDigit())
                        if let change = WatchesCopy.change(watch.summary.change, currency: watch.summary.best?.currency ?? "") {
                            Text(change)
                                .font(.hub.rowContext.weight(.semibold))
                                .foregroundStyle(
                                    (watch.summary.change?.amount ?? 0) < 0 ? Color.hub.statusOkText : Color.hub.statusPendingText)
                        }
                    }
                    if let site = watch.summary.best?.site {
                        Text(verbatim: WatchesCopy.string("watches.detail.on \(site)"))
                            .font(.hub.rowContext)
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                            .truncationMode(.middle)
                    }
                }
                if watch.history.count > 1 {
                    WatchSparkline(points: watch.history)
                        .frame(height: 56)
                        .accessibilityLabel(WatchesCopy.string("watches.detail.history"))
                        .accessibilityValue(historyValue(watch))
                }
                if let status = WatchesCopy.status(watch.summary.status) {
                    Label(status, systemImage: WatchesCopy.statusSymbol(watch.summary.status))
                        .font(.footnote)
                        .foregroundStyle(watch.summary.status == .paused ? Color.secondary : Color.hub.statusPendingText)
                }
                Text(scheduleLine(watch))
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            .padding(.vertical, Spacing.xxs)
        }
    }

    private func sitesSection(_ watch: WatchDetail) -> some View {
        Section {
            ForEach(watch.sites) { site in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        Text(WatchesCopy.site(site)).font(.hub.rowTitle)
                        if let how = WatchesCopy.how(site.how) {
                            Text(how).font(.hub.rowContext).foregroundStyle(.secondary)
                        }
                    }
                    Spacer()
                    VStack(alignment: .trailing, spacing: Spacing.xxs) {
                        Text(WatchesCopy.siteStatus(site.status))
                            .font(.hub.rowContext)
                            .foregroundStyle(site.status == .ready || site.status == .unknown ? Color.secondary : Color.hub.statusPendingText)
                        if site.count > 0 {
                            Text(WatchesCopy.string("watches.row.offers \(site.count)"))
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
                .accessibilityElement(children: .combine)
            }
        } header: {
            Text(WatchesCopy.string("watches.detail.sites"))
        } footer: {
            if watch.sites.contains(where: { $0.status == .needsComputer }) {
                SettingsFooter(WatchesCopy.string("watches.detail.sites.computer"))
            }
        }
    }

    private func rulesSection(_ watch: WatchDetail) -> some View {
        Section {
            let criteria = WatchesCopy.criteria(watch.criteria)
            LabeledContent(WatchesCopy.string("watches.detail.query")) {
                Text(([watch.summary.query] + criteria).joined(separator: " · "))
                    .multilineTextAlignment(.trailing)
            }
            let alerts = WatchesCopy.alerts(watch.alerts, currency: watch.criteria.currency)
            LabeledContent(WatchesCopy.string("watches.detail.alerts")) {
                Text(alerts.isEmpty ? WatchesCopy.string("watches.alert.none") : alerts.joined(separator: " · "))
                    .multilineTextAlignment(.trailing)
            }
            LabeledContent(WatchesCopy.string("watches.detail.spent")) {
                Text(WatchesCopy.string("watches.detail.spent.calls \(watch.spent.calls)"))
            }
        } header: {
            Text(WatchesCopy.string("watches.detail.rules"))
        } footer: {
            SettingsFooter(WatchesCopy.string("watches.detail.safety"))
        }
        .font(.hub.rowContext)
    }

    @ToolbarContentBuilder
    private func toolbar(_ watch: WatchDetail) -> some ToolbarContent {
        ToolbarItem(placement: .primaryAction) {
            Menu {
                Button(CommonCopy.edit, systemImage: "pencil") { editing = true }
                if watch.summary.paused {
                    Button(WatchesCopy.string("watches.resume"), systemImage: "play") { Task { await setPaused(false) } }
                } else {
                    Button(WatchesCopy.string("watches.pause"), systemImage: "pause") { Task { await setPaused(true) } }
                }
                Button(CommonCopy.delete, systemImage: "trash", role: .destructive) { deleting = true }
            } label: {
                Label(CommonCopy.more, systemImage: "ellipsis.circle")
            }
            .disabled(working)
        }
    }

    private func scheduleLine(_ watch: WatchDetail) -> String {
        var parts = [WatchesCopy.every(watch.summary.every, at: watch.summary.at)]
        if let last = watch.summary.lastRun {
            parts.append(WatchesCopy.string("watches.detail.looked \(RelativeAge().ago(last, now: HubClock.now))"))
        }
        return parts.joined(separator: " · ")
    }

    private func historyValue(_ watch: WatchDetail) -> String {
        guard let first = watch.history.first, let last = watch.history.last else { return "" }
        let currency = watch.summary.best?.currency ?? watch.criteria.currency
        return "\(WatchesCopy.price(first.price, currency)) → \(WatchesCopy.price(last.price, currency))"
    }

    // MARK: Hub

    private var client: any HubClientProtocol { model.repository.client }

    private func load() async {
        do throws(APIError) {
            watch = try await client.send(Routes.Watches.detail(id)).watch
            error = nil
        } catch {
            if case .notFound = error, watch != nil { gone = true } else { self.error = error }
        }
        if sites.isEmpty, let page = try? await client.send(Routes.Watches.list()) { sites = page.sites }
    }

    /// Opened: none of its offers is new any more, for the list's count. The offers on screen
    /// keep their mark until the next look.
    private func markSeen() async {
        guard (watch?.summary.newCount ?? 0) > 0 else { return }
        if (try? await client.send(Routes.Watches.seen(id))) != nil { WatchesChanges.shared.changed() }
    }

    private func setPaused(_ paused: Bool) async {
        working = true
        defer { working = false }
        do throws(APIError) {
            watch = try await client.send(Routes.Watches.setPaused(id, paused)).watch
            WatchesChanges.shared.changed()
        } catch {
            withAnimation { self.error = error }
        }
    }

    private func delete() async {
        working = true
        defer { working = false }
        do throws(APIError) {
            _ = try await client.send(Routes.Watches.delete(id))
        } catch {
            withAnimation { self.error = error }
            return
        }
        gone = true
        WatchesChanges.shared.changed()
        model.toasts.show(ToastItem(WatchesCopy.string("watches.deleted"), symbol: "trash", symbolColor: .hub.statusOk))
    }
}

/// The same thing on one or several sites: its title, then each offer with its site, price,
/// place and link. A title or place is the site's own words, shown as text only.
private struct WatchGroupSection: View {
    let group: WatchGroup
    let isFirst: Bool
    let open: (URL) -> Void

    var body: some View {
        Section {
            ForEach(group.offers) { offer in
                WatchOfferRow(offer: offer, open: open)
            }
        } header: {
            if isFirst {
                Text(WatchesCopy.string("watches.detail.offers"))
            }
        } footer: {
            if group.offers.count > 1 {
                SettingsFooter(WatchesCopy.string("watches.group.sites \(group.offers.count)"))
            }
        }
    }
}

private struct WatchOfferRow: View {
    let offer: WatchOffer
    let open: (URL) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xxs) {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                Text(verbatim: offer.title)
                    .font(.hub.rowTitle)
                    .lineLimit(3)
                Spacer(minLength: Spacing.s)
                Text(WatchesCopy.price(offer.price, offer.currency))
                    .font(.hub.rowTitle.monospacedDigit().weight(.semibold))
            }
            HStack(spacing: Spacing.xs) {
                if offer.isNew {
                    Text(WatchesCopy.string("watches.offer.new"))
                        .font(.caption.weight(.semibold))
                        .padding(.horizontal, Spacing.xs)
                        .background(Capsule().fill(Color.hub.tint.opacity(0.16)))
                        .foregroundStyle(Color.hub.tint)
                }
                Text(verbatim: ([offer.site, offer.place].filter { !$0.isEmpty }).joined(separator: " · "))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                if offer.available == false {
                    Text(WatchesCopy.string("watches.offer.sold_out"))
                        .font(.hub.rowContext)
                        .foregroundStyle(Color.hub.statusPendingText)
                }
                Spacer(minLength: 0)
                if let url = offer.url {
                    Button(WatchesCopy.string("watches.offer.open"), systemImage: "arrow.up.right.square") { open(url) }
                        .labelStyle(.iconOnly)
                        .buttonStyle(.borderless)
                        .accessibilityLabel(WatchesCopy.string("watches.offer.open.a11y \(offer.site)"))
                }
            }
            if offer.history.count > 1, let first = offer.history.first?.price {
                Text(WatchesCopy.string("watches.offer.was \(WatchesCopy.price(first, offer.currency))"))
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            if offer.flagged {
                Label(WatchesCopy.string("watches.offer.flagged"), systemImage: "exclamationmark.shield")
                    .font(.footnote)
                    .foregroundStyle(Color.hub.statusPendingText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.vertical, Spacing.xxs)
        .contextMenu {
            if let url = offer.url {
                Button(WatchesCopy.string("watches.offer.open"), systemImage: "safari") { open(url) }
                Button(CommonCopy.copy, systemImage: "doc.on.doc") { Clipboard.copy(url.absoluteString) }
            }
        }
    }
}

/// The best price at each change, drawn as a line: lower is better, so the last point is marked.
struct WatchSparkline: View {
    let points: [WatchPricePoint]

    var body: some View {
        GeometryReader { geometry in
            let prices = points.map(\.price)
            let low = prices.min() ?? 0
            let high = prices.max() ?? 1
            let span = max(high - low, 1)
            let times = points.map { $0.at.timeIntervalSince1970 }
            let start = times.first ?? 0
            let width = max((times.last ?? 1) - start, 1)
            let inset: CGFloat = 4
            let location = { (point: WatchPricePoint) -> CGPoint in
                CGPoint(
                    x: inset + (geometry.size.width - 2 * inset) * (point.at.timeIntervalSince1970 - start) / width,
                    y: inset + (geometry.size.height - 2 * inset) * (high - point.price) / span)
            }
            ZStack {
                Path { path in
                    for (index, point) in points.enumerated() {
                        let spot = location(point)
                        if index == 0 { path.move(to: spot) } else { path.addLine(to: spot) }
                    }
                }
                .stroke(Color.hub.tint, style: StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
                if let last = points.last {
                    Circle()
                        .fill(Color.hub.tint)
                        .frame(width: 7, height: 7)
                        .position(location(last))
                }
            }
        }
    }
}
