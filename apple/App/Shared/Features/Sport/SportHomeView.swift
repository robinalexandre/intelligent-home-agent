import HubCore
import HubDesign
import HubStore
import SwiftUI

/// Sport home (DESIGN §7.2): "Historique des séances", one row per programme, then the planned
/// sessions.
struct SportHomeView: View {
    @Environment(GuidesStore.self) private var guides
    @Environment(LogsStore.self) private var logs
    @Environment(Router.self) private var router
    @Environment(HubCapabilities.self) private var capabilities
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.paneContext) private var paneContext
    /// Inside `SportPanes`: rows select into the detail instead of pushing a route.
    var selection: Binding<SportRoute?>?

    var body: some View {
        List {
            SportStatusBanner(error: guides.workouts == nil ? nil : guides.state.error, dataFrom: guides.listFetchedAt) { reload() }
                .listRowInsets(EdgeInsets(top: Spacing.s, leading: Spacing.l, bottom: Spacing.s, trailing: Spacing.l))
                .listRowBackground(Color.clear)
                .listRowSeparator(.hidden)

            Section {
                link(.history(day: nil, week: true)) {
                    HistoryRow(thisWeek: logs.logs(inWeekOf: today)?.count, pending: logs.pendingCount)
                }
            }

            if capabilities.offers(.goals) {
                // Sport and activity are one line of the hubs: the goals and the week sit under it.
                Section {
                    Button { router.open(.activity) } label: {
                        Label(Place.activity.title, systemImage: Place.activity.symbol)
                    }
                }
            }

            programmes

            PlannedSessionsSection()
        }
        .sportListStyle()
        .navigationTitle(SportCopy.title)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button {
                    router.open(.sport(.newLog(guideID: nil)))
                } label: {
                    Label(SportCopy.sessionLogged, systemImage: "plus")
                }
                .disabled(!canLog)
            }
            #if os(macOS)
            ToolbarItem(placement: .primaryAction) {
                SportRefreshButton { await load() }
            }
            #endif
        }
        .menuBarActions(\.sectionActions, sectionActions)
        .refreshable { await load() }
        .task { await load() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { Task { await logs.syncWithOutbox() } }
        }
    }

    private var canLog: Bool { !(guides.workouts?.isEmpty ?? true) }

    /// ⌘N and ⌘R (DESIGN §3.4).
    private var sectionActions: SectionActions {
        let router = self.router
        var actions = SectionActions(refresh: { await load() })
        if canLog {
            actions.newItem = { @MainActor in router.open(.sport(.newLog(guideID: nil))) }
        }
        return actions
    }

    @ViewBuilder private var programmes: some View {
        switch (guides.workouts, guides.state) {
        case (let workouts?, _) where !workouts.isEmpty:
            Section {
                ForEach(workouts) { programme in
                    link(.programme(guideID: programme.id)) {
                        ProgrammeRow(programme: programme, latest: logs.latest(guideID: programme.id))
                    }
                }
            } header: {
                SportSectionTitle(title: SportCopy.string("sport.home.programmes"))
            }
        case (.some, _):
            Section {
                EmptyState(SportCopy.string("sport.home.empty"), symbol: "figure.strengthtraining.traditional")
                    .listRowInsets(EdgeInsets())
            }
        case (nil, .failed(let error, _)) where error.isConnectivity:
            Section {
                EmptyState.offline { reload() }.listRowInsets(EdgeInsets())
            }
        case (nil, .failed(let error, _)):
            Section {
                SportErrorState(error: error) { reload() }.listRowInsets(EdgeInsets())
            }
        default:
            Section {
                SportSkeleton(rows: 2)
            } header: {
                SportSectionTitle(title: SportCopy.string("sport.home.programmes"))
            }
        }
    }

    @ViewBuilder private func link<Label: View>(_ route: SportRoute, @ViewBuilder label: () -> Label) -> some View {
        if selection != nil {
            PaneLink(value: route, label: label)
        } else if paneContext.isSplit {
            // The list pane of the tab's panes: the programme opens beside it, highlighted.
            PaneLink(value: Route.sport(route), label: label)
        } else {
            NavigationLink(value: Route.sport(route), label: label)
        }
    }

    private var today: LocalDay { HubClock.today(in: .current) }

    private func load() async {
        async let list: Void = guides.refresh()
        async let week: Void = logs.refresh(week: today)
        async let recent: Void = logs.refreshRecent()
        async let schedule: Void = guides.refreshSchedule()
        _ = await (list, week, recent, schedule)
    }

    private func reload() {
        Task { await load() }
    }
}

/// "Historique des séances" with this week's count.
private struct HistoryRow: View {
    let thisWeek: Int?
    let pending: Int
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        Group {
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    text
                    HStack(spacing: Spacing.s) { badges }
                }
            } else {
                HStack(spacing: Spacing.m) {
                    SportSymbolTile(symbol: "chart.line.uptrend.xyaxis")
                    text
                    Spacer(minLength: Spacing.s)
                    badges
                }
            }
        }
        .padding(.vertical, Spacing.xxs)
        .accessibilityElement(children: .combine)
    }

    private var text: some View {
        VStack(alignment: .leading, spacing: Spacing.xxs) {
            Text(SportCopy.string("sport.home.history.title"))
                .font(.hub.rowTitle.weight(.semibold))
            Text(SportCopy.string("sport.home.history.subtitle"))
                .font(.hub.rowContext)
                .foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private var badges: some View {
        if let thisWeek, thisWeek > 0 {
            Text(typeSize.isAccessibilitySize ? SportCopy.string("sport.home.history.week \(thisWeek)") : String(thisWeek))
                .font(typeSize.isAccessibilitySize ? .hub.rowContext : .hub.number(.headline))
                .foregroundStyle(.primary)
                .accessibilityLabel(SportCopy.string("sport.home.history.week \(thisWeek)"))
        }
        if pending > 0 {
            Image(systemName: "arrow.triangle.2.circlepath")
                .foregroundStyle(Color.hub.statusPendingText)
                .accessibilityLabel(SportCopy.string("sport.history.pending \(pending)"))
        }
    }
}

/// A programme: its title, its sessions, and the latest one done.
private struct ProgrammeRow: View {
    let programme: GuideSummary
    let latest: WorkoutLog?
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        HStack(alignment: typeSize.isAccessibilitySize ? .top : .center, spacing: Spacing.m) {
            if !typeSize.isAccessibilitySize {
                SportSymbolTile(symbol: "figure.strengthtraining.traditional")
            }
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(programme.title)
                    .font(.hub.rowTitle.weight(.semibold))
                    .lineLimit(2)
                if let sessions = programme.sessions, !sessions.isEmpty {
                    Text(sessions.joined(separator: " · "))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
                if let latest {
                    Label {
                        Text(SportCopy.string("sport.home.latest \(latest.session) \(RelativeAge().ago(latest.sortDate, now: HubClock.now))"))
                    } icon: {
                        Image(systemName: "checkmark.circle.fill").foregroundStyle(Color.hub.domainSport)
                    }
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
                    .labelStyle(SportCompactLabelStyle())
                }
            }
        }
        .padding(.vertical, Spacing.xxs)
        .accessibilityElement(children: .combine)
    }
}

/// Icon and title close together, aligned on the first line.
struct SportCompactLabelStyle: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.xs) {
            configuration.icon.imageScale(.small)
            configuration.title
        }
    }
}

extension View {
    /// Inset grouped on iPhone; a plain inset list on the Mac, where it sits in the list column.
    func sportListStyle() -> some View {
        #if os(iOS)
        listStyle(.insetGrouped)
        #else
        listStyle(.inset)
        #endif
    }
}

#Preview {
    NavigationStack { SportHomeView() }
        .previewEnvironment()
}
