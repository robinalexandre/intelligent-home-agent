import HubCore
import HubDesign
import HubStore
import SwiftUI

/// The `tabViewBottomAccessory` shown while a workout, a stepper or a timer is live
/// (DESIGN §7.9). The tab view of the shell (A7) shows it when `isLive`. With several live
/// things it shows the most urgent (a ringing timer, then the workout, then the soonest timer,
/// then the stepper) and how many others there are; a tap goes back to it.
struct NowBar: View {
    @Environment(WorkoutEngine.self) private var workout
    @Environment(TimerEngine.self) private var timers
    @Environment(GuidesStore.self) private var guides
    @Environment(Router.self) private var router
    @Environment(\.tabViewBottomAccessoryPlacement) private var placement
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ScaledMetric(relativeTo: .subheadline) private var ringSize: CGFloat = 26

    static func isLive(workout: WorkoutEngine, timers: TimerEngine) -> Bool {
        workout.isRunning || timers.hasLive || timers.hasLiveCooking
    }

    enum Item: Hashable {
        case ringing(KitchenTimer)
        case workout(WorkoutEngine.Live)
        case timer(KitchenTimer)
        case cooking(TimerEngine.Cooking)
    }

    /// Every live thing, most urgent first.
    var items: [Item] {
        var items: [Item] = timers.board.ringing.map(Item.ringing)
        if let live = workout.live { items.append(.workout(live)) }
        items += timers.board.running(at: .now).map(Item.timer)
        if let cooking = timers.cooking { items.append(.cooking(cooking)) }
        return items
    }

    var body: some View {
        let items = items
        if let shown = items.first {
            // Two sibling buttons, never one inside the other: a nested button's tap can go
            // to the outer one.
            HStack(spacing: Spacing.s) {
                Button { open(shown) } label: {
                    HStack(spacing: Spacing.m) {
                        leading(shown)
                            .frame(width: ringSize, height: ringSize)
                        VStack(alignment: .leading, spacing: 0) {
                            Text(title(shown))
                                .font(.subheadline.weight(.semibold))
                                .lineLimit(1)
                            if placement != .inline, let subtitle = subtitle(shown) {
                                Text(subtitle)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(1)
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        trailing(shown)
                        if items.count > 1 {
                            Text(TimersCopy.more(items.count - 1))
                                .font(.hub.number(.caption, weight: .bold))
                                .foregroundStyle(.secondary)
                                .padding(.horizontal, Spacing.s)
                                .padding(.vertical, 3)
                                .background(.fill.tertiary, in: .capsule)
                                .accessibilityLabel(TimersCopy.moreSpoken(items.count - 1))
                        }
                    }
                    .frame(maxHeight: .infinity)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityElement(children: .combine)
                .accessibilityHint(TimersCopy.nowBarOpen)
                .accessibilityActions { namedActions(shown) }
                .contextMenu { namedActions(shown) }
                if case .ringing(let timer) = shown {
                    CircleButton(TimersCopy.stop, symbol: "checkmark", prominent: true) { timers.dismiss(timer.key) }
                        .padding(.vertical, -Spacing.s)
                }
            }
            .padding(.horizontal, Spacing.l)
            .kitchenConnection()
            .animation(HubMotion.adapted(HubMotion.spring, reduceMotion: reduceMotion), value: shown)
        }
    }

    /// "Arrêter" while a timer rings, "Arrêter le pas à pas" on a stepper; nothing otherwise.
    @ViewBuilder
    private func namedActions(_ item: Item) -> some View {
        switch item {
        case .ringing:
            Button(TimersCopy.stop, systemImage: "checkmark") { stopRinging() }
        case .cooking(let cooking):
            Button(RecipesCopy.stopStepper, systemImage: "xmark") { timers.finishCooking(guideID: cooking.guideID) }
        case .workout, .timer:
            EmptyView()
        }
    }

    // MARK: Pieces

    @ViewBuilder
    private func leading(_ item: Item) -> some View {
        switch item {
        case .ringing(let timer):
            TimerRing(progress: 0, ringing: true, lineWidth: 3)
                .overlay { Image(systemName: "bell.fill").font(.system(size: ringSize * 0.38, weight: .bold)).foregroundStyle(Color.hub.timerAlarm) }
                .modifier(Wiggle(trigger: timers.ringPulse, isOn: !reduceMotion && timer.done))
        case .timer(let timer):
            TimelineView(.animation(minimumInterval: 0.25, paused: timer.isPaused)) { context in
                TimerRing(progress: 1 - timer.progress(at: context.date), ringing: false, paused: timer.isPaused, lineWidth: 3)
            }
        case .workout(let live):
            TimelineView(.animation(minimumInterval: 0.25, paused: live.stepEndsAt == nil)) { context in
                PhaseRing(phase: step(of: live)?.kind ?? .prepare, progress: workoutProgress(live, at: context.date), lineWidth: 3)
            }
        case .cooking:
            Image(systemName: "frying.pan.fill")
                .font(.system(size: ringSize * 0.5, weight: .semibold))
                .foregroundStyle(Color.hub.domainRecipes)
                .frame(width: ringSize, height: ringSize)
                .background(Color.hub.domainRecipes.opacity(0.15), in: .circle)
        }
    }

    @ViewBuilder
    private func trailing(_ item: Item) -> some View {
        switch item {
        case .ringing:
            EmptyView()
        case .timer(let timer):
            TimerCountdown(timer: timer, font: .hub.number(.subheadline, weight: .semibold))
        case .workout(let live):
            if let end = live.stepEndsAt {
                Text(timerInterval: Date.now...max(Date.now, end), countsDown: true)
                    .font(.hub.number(.subheadline, weight: .semibold))
                    .monospacedDigit()
                    .fixedSize()
            } else if let left = live.pausedRemaining {
                Text(verbatim: Formatters.clock(left))
                    .font(.hub.number(.subheadline, weight: .semibold))
                    .foregroundStyle(.secondary)
            }
        case .cooking:
            Image(systemName: "chevron.up")
                .font(.footnote.weight(.bold))
                .foregroundStyle(.tertiary)
                .accessibilityHidden(true)
        }
    }

    private func title(_ item: Item) -> String {
        switch item {
        case .ringing(let timer), .timer(let timer): timer.label
        case .workout(let live): exerciseName(live) ?? live.guide.title
        case .cooking(let cooking):
            RecipesCopy.stepPosition(cooking.step + 1, of: summary(cooking.guideID)?.steps ?? cooking.step + 1)
        }
    }

    private func subtitle(_ item: Item) -> String? {
        switch item {
        case .ringing: TimersCopy.ringingSection
        case .timer(let timer):
            timer.guide.isEmpty ? (timer.isPaused ? TimersCopy.paused : TimersCopy.freeTimer) : timer.guide
        case .workout(let live): step(of: live)?.kind.label
        case .cooking(let cooking): summary(cooking.guideID)?.title
        }
    }

    // MARK: Data

    private func summary(_ guideID: String) -> GuideSummary? {
        guides.state.value?.guides.first { $0.id == guideID }
    }

    private func step(of live: WorkoutEngine.Live) -> Timeline.Step? {
        live.timeline[live.run.index]
    }

    private func exerciseName(_ live: WorkoutEngine.Live) -> String? {
        guard let step = step(of: live), live.guide.sessions.indices.contains(live.session) else { return nil }
        let circuits = live.guide.sessions[live.session].circuits
        guard circuits.indices.contains(step.circuit), circuits[step.circuit].exercises.indices.contains(step.exercise) else { return nil }
        return circuits[step.circuit].exercises[step.exercise].name
    }

    private func workoutProgress(_ live: WorkoutEngine.Live, at now: Date) -> Double {
        guard let step = step(of: live), step.seconds > 0 else { return 1 }
        let left = live.stepEndsAt.map { max(0, $0.timeIntervalSince(now)) } ?? live.pausedRemaining ?? 0
        return min(1, max(0, 1 - left / Double(step.seconds)))
    }

    private func open(_ item: Item) {
        switch item {
        case .ringing, .timer: router.open(.timers(.board))
        case .workout(let live): router.open(.runner(.workout(guideID: live.guide.id, session: live.session)))
        case .cooking(let cooking): router.open(.recipes(.stepper(guideID: cooking.guideID, step: nil)))
        }
    }

    private func stopRinging() {
        timers.dismissAll()
    }
}

/// `-HubDemo nowbar` in mock mode: the Now bar in a real tab view with fixture timers, for
/// screenshots until the shell's tab view (A7) carries it.
struct NowBarDemoHarness: View {
    @State private var tab = Router.Tab.perso

    var body: some View {
        TabView(selection: $tab) {
            Tab(Feature.today.title, systemImage: "tray.full", value: Router.Tab.today) { placeholder(.today) }
            Tab(ShellCopy.hub(.pro), systemImage: "chevron.left.forwardslash.chevron.right", value: Router.Tab.pro) { placeholder(.dev) }
            Tab(ShellCopy.hub(.perso), systemImage: "house", value: Router.Tab.perso) {
                NavigationStack {
                    RecipesRootView(route: .list(kind: .recipe))
                        .navigationDestination(for: Route.self) { RouteView(route: $0) }
                }
            }
            Tab(value: Router.Tab.search, role: .search) { placeholder(.search) }
        }
        .tabViewBottomAccessory { NowBar() }
    }

    private func placeholder(_ feature: Feature) -> some View {
        NavigationStack { FeaturePlaceholder(feature, route: feature.rootRoute) }
    }
}
