import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Activité (docs/hub-api.md §30): this week at a glance and a progress ring per long-term goal.
/// The hub measures; a figure no source gives is empty here, never zero, and a goal over it shows
/// no ring. Goals are made, changed and deleted from here; a body goal has no period.
struct ActivityRootView: View {
    @Environment(AppModel.self) private var model
    @State private var page: ActivityPage?
    @State private var loaded = false
    @State private var error: APIError?
    @State private var sheet: GoalSheet?
    @State private var deleting: Goal?

    var body: some View {
        Form {
            if let error {
                Section {
                    AssistantErrorRow(error: error, off: ActivityCopy.string("activity.off")) {
                        self.error = nil
                        Task { await load() }
                    }
                }
            }
            if !loaded && error == nil {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
            if model.capabilities.offers(HubFeature.guides) {
                Section {
                    Button { model.router.open(.sport(.home)) } label: {
                        Label(Place.sport.title, systemImage: Place.sport.symbol)
                    }
                }
            }
            if let page {
                weekSection(page)
                goalsSection(page)
            }
        }
        .settingsForm()
        .navigationTitle(Place.activity.title)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.automatic)
        #endif
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button(ActivityCopy.string("activity.goal.new"), systemImage: "plus") { sheet = GoalSheet(goal: nil) }
                    .disabled(page.map { $0.goals.count >= Self.goalLimit || $0.catalog.offered.isEmpty } ?? true)
            }
        }
        .task { await load() }
        .refreshable { await load() }
        .sheet(item: $sheet) { sheet in
            NavigationStack {
                GoalFormView(goal: sheet.goal, catalog: page?.catalog ?? GoalCatalog()) { Task { await load() } }
            }
        }
        .confirmationDialog(
            deleting.map(ActivityCopy.title) ?? "", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }),
            titleVisibility: .visible
        ) {
            Button(CommonCopy.delete, role: .destructive) {
                if let goal = deleting { Task { await delete(goal) } }
            }
        }
    }

    static let goalLimit = 20

    // MARK: Week

    private func weekSection(_ page: ActivityPage) -> some View {
        Section {
            LabeledContent(ActivityCopy.string("activity.week.sessions")) {
                Text(page.week.sessions.map(String.init) ?? "–")
                    .font(.hub.rowTitle.monospacedDigit().weight(.semibold))
            }
            WeekBars(
                title: ActivityCopy.string("activity.week.steps"), days: page.week.days, today: page.week.today,
                tint: Color.hub.domainSport, value: \.steps, unit: { ActivityCopy.number($0) })
            WeekBars(
                title: ActivityCopy.string("activity.week.active"), days: page.week.days, today: page.week.today,
                tint: Color.hub.tint, value: \.activeMinutes,
                unit: { ActivityCopy.string("activity.figure.minutes \(ActivityCopy.number($0))") })
        } header: {
            Text(ActivityCopy.string("activity.week.title"))
        } footer: {
            if !page.hasWeekFigures { SettingsFooter(ActivityCopy.string("activity.week.empty")) }
        }
    }

    // MARK: Goals

    private func goalsSection(_ page: ActivityPage) -> some View {
        Section {
            if page.goals.isEmpty {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text(ActivityCopy.string("activity.empty.title")).font(.hub.rowTitle.weight(.semibold))
                    Text(ActivityCopy.string("activity.empty.text"))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.vertical, Spacing.xxs)
            }
            ForEach(page.goals) { goal in
                Button { sheet = GoalSheet(goal: goal) } label: { GoalRow(goal: goal) }
                    .buttonStyle(.plain)
                    .contextMenu {
                        Button(ActivityCopy.string("activity.goal.edit"), systemImage: "pencil") { sheet = GoalSheet(goal: goal) }
                        Button(CommonCopy.delete, systemImage: "trash", role: .destructive) { deleting = goal }
                    }
                    .swipeActions {
                        Button(CommonCopy.delete, systemImage: "trash", role: .destructive) { deleting = goal }
                    }
            }
        } header: {
            Text(ActivityCopy.string("activity.goals.title"))
        }
    }

    // MARK: Loading

    private func load() async {
        do throws(APIError) {
            page = try await model.repository.client.send(Routes.Goals.activity())
            error = nil
        } catch {
            self.error = error
        }
        loaded = true
    }

    private func delete(_ goal: Goal) async {
        deleting = nil
        do throws(APIError) {
            _ = try await model.repository.client.send(Routes.Goals.delete(goal.id))
            await load()
        } catch {
            if case .notFound = error { await load() } else { self.error = error }
        }
    }
}

struct GoalSheet: Identifiable {
    let goal: Goal?
    var id: String { goal?.id ?? "new" }
}

/// A goal in the list: its ring, its name, where it stands and what it asks.
private struct GoalRow: View {
    let goal: Goal

    var body: some View {
        HStack(spacing: Spacing.m) {
            GoalRing(goal: goal)
                .frame(width: 48, height: 48)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(ActivityCopy.title(goal)).font(.hub.rowTitle).lineLimit(2)
                Text(ActivityCopy.standing(goal))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                if goal.label != nil {
                    Text(ActivityCopy.sentence(goal)).font(.footnote).foregroundStyle(.secondary).lineLimit(2)
                }
                Text(ActivityCopy.status(goal.status))
                    .font(.footnote.weight(.medium))
                    .foregroundStyle(GoalRing.textTone(goal.status))
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, Spacing.xxs)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }
}

/// The ring of a goal. A goal with no status or figure to draw (`unknown`) shows its metric's
/// symbol and no ring: the hub has no reading to measure it against.
struct GoalRing: View {
    let goal: Goal
    @Environment(\.colorSchemeContrast) private var contrast

    var body: some View {
        if let fraction = goal.progress?.ringFraction {
            ZStack {
                Circle().stroke(Color.primary.opacity(contrast == .increased ? 0.32 : 0.12), lineWidth: 6)
                Circle()
                    .trim(from: 0, to: max(fraction, 0.004))
                    .stroke(Self.tone(goal.status), style: StrokeStyle(lineWidth: 6, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                if goal.status == .done {
                    Image(systemName: "checkmark").font(.footnote.weight(.bold)).foregroundStyle(Self.tone(.done))
                } else {
                    Text(fraction.formatted(.percent.locale(.hub).precision(.fractionLength(0))))
                        .font(.caption2.monospacedDigit())
                        .foregroundStyle(.secondary)
                        .minimumScaleFactor(0.7)
                }
            }
            .padding(3)
            .accessibilityHidden(true)
        } else {
            Image(systemName: ActivityCopy.metricSymbol(goal.metric))
                .font(.title3)
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .accessibilityHidden(true)
        }
    }

    static func tone(_ status: GoalStatus) -> Color {
        switch status {
        case .done: Color.hub.statusOk
        case .onTrack: Color.hub.tint
        case .behind: Color.hub.statusPending
        case .unknown: .secondary
        }
    }

    static func textTone(_ status: GoalStatus) -> Color {
        switch status {
        case .done: Color.hub.statusOkText
        case .onTrack: .secondary
        case .behind: Color.hub.statusPendingText
        case .unknown: .secondary
        }
    }
}

/// Seven small bars, Monday to Sunday, for one figure. A day with no figure has no bar (not a
/// zero one), and the days to come are dimmed.
struct WeekBars: View {
    let title: String
    let days: [ActivityDay]
    let today: String
    let tint: Color
    let value: KeyPath<ActivityDay, Double?>
    let unit: (Double) -> String

    private static let height: CGFloat = 44

    var body: some View {
        let peak = max(days.compactMap { $0[keyPath: value] }.max() ?? 0, 1)
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(title).font(.hub.rowContext).foregroundStyle(.secondary)
            HStack(alignment: .bottom, spacing: Spacing.s) {
                ForEach(days) { day in
                    VStack(spacing: Spacing.xs) {
                        bar(day, peak: peak)
                        Text(ActivityCopy.weekday(day.date))
                            .font(.caption2.weight(day.date == today ? .bold : .regular))
                            .foregroundStyle(day.date == today ? Color.primary : .secondary)
                    }
                    .frame(maxWidth: .infinity)
                    .opacity(day.future ? 0.35 : 1)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(label(day))
                }
            }
        }
        .padding(.vertical, Spacing.xxs)
    }

    @ViewBuilder
    private func bar(_ day: ActivityDay, peak: Double) -> some View {
        ZStack(alignment: .bottom) {
            RoundedRectangle(cornerRadius: 3, style: .continuous)
                .fill(Color.primary.opacity(0.06))
                .frame(height: Self.height)
            if let figure = day[keyPath: value], !day.future {
                RoundedRectangle(cornerRadius: 3, style: .continuous)
                    .fill(tint)
                    .frame(height: max(Self.height * figure / peak, figure > 0 ? 3 : 0))
            }
        }
        .frame(maxWidth: 28)
    }

    private func label(_ day: ActivityDay) -> String {
        let name = ActivityCopy.weekdayName(day.date)
        guard !day.future, let figure = day[keyPath: value] else { return "\(name), \(title): –" }
        return "\(name), \(title): \(unit(figure))"
    }
}
