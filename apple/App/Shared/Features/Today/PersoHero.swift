import HubCore
import HubDesign
import HubStore
import SwiftUI

/// The Perso hero card (DESIGN §7.1), on Aujourd'hui in Perso and Tout scopes and at the top of
/// the Perso hub: one card at a time, first match of `PersoHeroChoice`. It reads the engines and
/// the stores itself, so the hub only places it; it takes no room when there is nothing to show.
struct PersoHero: View {
    @Environment(AppModel.self) private var model
    @State private var saved: LocalSnapshot?

    var body: some View {
        let resolver = PersoHeroResolver(model: model, saved: saved)
        Group {
            if let choice = resolver.choice() {
                PersoHeroCard(choice: choice)
            }
        }
        .task { await load() }
    }

    private func load() async {
        saved = await model.repository.stores.local.value
        if model.guides.state.value == nil { await model.guides.refresh() }
        let today = LocalDay.today()
        if model.capabilities.offers(HubFeature.meals), model.meals.state(day: today).value == nil {
            await model.meals.refresh(day: today)
        }
        if let next = makeResolver(saved).nextSessionGuideID, model.guides.guides[next]?.value == nil {
            await model.guides.load(guide: next)
        }
    }

    private func makeResolver(_ saved: LocalSnapshot?) -> PersoHeroResolver {
        PersoHeroResolver(model: model, saved: saved)
    }
}

/// Gathers the hero's inputs from the engines, the stores and the saved local state.
@MainActor
struct PersoHeroResolver {
    let model: AppModel
    let saved: LocalSnapshot?
    var now: Date = HubClock.now
    /// On Aujourd'hui, "En cours" already shows the live workout, the timers and the cooking
    /// stepper: the hero leaves them to it and falls through to the next priority.
    var leavesLiveToRunning = false

    func choice() -> PersoHeroChoice? {
        PersoHeroChoice.choose(inputs)
    }

    var inputs: PersoHeroChoice.Inputs {
        let live = leavesLiveToRunning
        return PersoHeroChoice.Inputs(
            savedRun: live && model.workout.live != nil ? nil : savedRun,
            timers: live ? TimerBoard() : model.timers.board,
            cooking: live ? nil : cooking,
            localTime: LocalTime(now), mealsLogged: mealsLogged, nextSession: nextSession,
            sessionGate: model.overview.state.value?.today.sessionGate ?? .scheduled(nil), now: now)
    }

    var nextSessionGuideID: String? { programme?.id }

    private var summaries: [GuideSummary] { model.guides.state.value?.guides ?? [] }

    private func guide(_ id: String) -> Guide? { model.guides.guides[id]?.value?.guide }

    private var savedRun: PersoHeroChoice.SavedRun? {
        if let live = model.workout.live {
            return PersoHeroChoice.SavedRun(
                guideID: live.guide.id, session: live.run.session,
                sessionName: live.guide.sessions.heroElement(at: live.run.session)?.name ?? live.guide.title,
                step: live.run.index + 1, steps: live.timeline.steps.count, updated: live.run.updated)
        }
        guard let saved else { return nil }
        let resumable = saved.runs.filter { $0.value.isResumable(at: now) }
        guard let (guideID, run) = resumable.max(by: { $0.value.updated < $1.value.updated }) else { return nil }
        let session = guide(guideID)?.sessions.heroElement(at: run.session)
        let name = session?.name
            ?? summaries.first { $0.id == guideID }?.sessions?.heroElement(at: run.session)
            ?? summaries.first { $0.id == guideID }?.title ?? ""
        return PersoHeroChoice.SavedRun(
            guideID: guideID, session: run.session, sessionName: name, step: run.index + 1,
            steps: session?.timeline.steps.count ?? 0, updated: run.updated)
    }

    /// The cooking stepper left at a step, read from the saved local state.
    var cooking: PersoHeroChoice.SavedCooking? {
        guard let saved, let (guideID, cooking) = saved.cooking.max(by: { $0.value.updated < $1.value.updated }),
              let summary = summaries.first(where: { $0.id == guideID })
        else { return nil }
        return PersoHeroChoice.SavedCooking(
            guideID: guideID, title: summary.title, step: cooking.step + 1,
            steps: guide(guideID)?.steps.count ?? summary.steps ?? 0)
    }

    /// Nil while the journal is off on the hub (opt-in): no meal card, the next one shows.
    private var mealsLogged: Set<Moment>? {
        guard model.capabilities.offers(HubFeature.meals),
              let day = model.meals.state(day: LocalDay.today(now: now)).value
        else { return nil }
        return Set(day.meals.compactMap { Moment(rawValue: $0.moment.rawValue) })
    }

    /// The most recent programme: the one of the last session done, else the latest updated.
    private var programme: GuideSummary? {
        let workouts = summaries.filter { $0.kind == .workout && !($0.sessions ?? []).isEmpty }
        if let title = model.overview.state.value?.today.lastWorkout?.guideTitle,
           let match = workouts.first(where: { $0.title == title }) {
            return match
        }
        return workouts.max { ($0.updatedAt ?? .distantPast) < ($1.updatedAt ?? .distantPast) }
    }

    private var nextSession: PersoHeroChoice.NextSession? {
        guard let programme, let names = programme.sessions else { return nil }
        let last = model.overview.state.value?.today.lastWorkout
        let after = last?.guideTitle == programme.title ? last?.session : nil
        guard let index = PersoHeroChoice.nextSessionIndex(after: after, in: names) else { return nil }
        return PersoHeroChoice.NextSession(
            guideID: programme.id, guideTitle: programme.title, session: index, sessionName: names[index],
            estimate: guide(programme.id)?.sessions.heroElement(at: index)?.estimateLabel)
    }
}

/// The card itself: 22 pt corners, one symbol, the line that matters, one or two buttons. The
/// top of the card is a real button to the card's screen (the programme, the journal), so the
/// keyboard and VoiceOver reach it as well as a tap.
struct PersoHeroCard: View {
    let choice: PersoHeroChoice
    /// How a pushed route opens: Aujourd'hui puts it in its detail pane; elsewhere the router
    /// pushes it. Sheets and covers always go through the router.
    var open: (@MainActor (Route) -> Void)?
    @Environment(Router.self) private var router
    @Environment(TimerEngine.self) private var timers
    @ScaledMetric(relativeTo: .title2) private var badge: CGFloat = TodayMetrics.heroBadge

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            if let route = content.cardRoute {
                Button { go(route) } label: { header }
                    .buttonStyle(.plain)
                    .accessibilityHint(Text(TodayCopy.string("hero.open.hint")))
            } else {
                header
            }
            buttons
        }
        .padding(Spacing.cardPadding)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.fill.quaternary, in: RoundedRectangle.hub(Radius.hero))
    }

    private var header: some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            symbolBadge
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(content.kicker)
                    .font(.hub.kicker)
                    .foregroundStyle(.secondary)
                Text(content.title)
                    .font(.hub.number(.title2))
                    .foregroundStyle(.primary)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                if let subtitle = content.subtitle {
                    subtitleView(subtitle)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }

    private func go(_ route: Route) {
        if route.presentation == .push, let open {
            open(route)
        } else {
            router.open(route)
        }
    }

    private var symbolBadge: some View {
        ZStack {
            if case .timer(let timer, _) = choice {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    TimerRing(progress: timer.progress(at: context.date), ringing: timer.done, lineWidth: TodayMetrics.miniRingStroke)
                }
            } else {
                Circle().fill(content.color.opacity(TodayMetrics.symbolFill))
            }
            Image(systemName: content.symbol)
                .symbolRenderingMode(.hierarchical)
                .font(.hub.sectionTitle)
                .foregroundStyle(content.color)
        }
        .frame(width: badge, height: badge)
        .accessibilityHidden(true)
    }

    @ViewBuilder
    private func subtitleView(_ subtitle: HeroContent.Subtitle) -> some View {
        switch subtitle {
        case .text(let text):
            Text(text)
                .font(.hub.rowContext)
                .foregroundStyle(.secondary)
        case .countdown(let end, let label):
            HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    Text(timerInterval: context.date...max(context.date, end), countsDown: true)
                        .font(.hub.value)
                        .foregroundStyle(.primary)
                }
                Text(label)
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
            }
        }
    }

    private var buttons: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: Spacing.s) { buttonList(stacked: false) }
            VStack(alignment: .leading, spacing: Spacing.s) { buttonList(stacked: true) }
        }
    }

    @ViewBuilder
    private func buttonList(stacked: Bool) -> some View {
        ForEach(content.buttons) { button in
            let label = Button {
                perform(button.action)
            } label: {
                Label(button.title, systemImage: button.symbol)
                    .labelStyle(button.iconOnly && !stacked ? AnyLabelStyle(.iconOnly) : AnyLabelStyle(.titleAndIcon))
                    .font(.hub.rowTitleUnread)
                    .frame(maxWidth: stacked ? .infinity : nil)
                    .padding(.horizontal, button.iconOnly && !stacked ? 0 : Spacing.xs)
            }
            .buttonBorderShape(.capsule)
            #if os(iOS)
            .controlSize(.large)
            #endif
            .accessibilityLabel(button.title)
            if button.prominent {
                #if os(iOS)
                label.buttonStyle(.borderedProminent).tint(Color.hub.tint).foregroundStyle(Color.hub.onTint)
                #else
                // The Mac greys the bezel of an inactive window and switches the label with it.
                label.buttonStyle(.borderedProminent).tint(Color.hub.tint)
                #endif
            } else {
                label.buttonStyle(.bordered).tint(Color.hub.tint)
            }
        }
    }

    private func perform(_ action: HeroContent.Action) {
        switch action {
        case .open(let route): go(route)
        case .dismissTimer(let key): timers.dismiss(key)
        }
    }

    private var content: HeroContent { HeroContent(choice) }
}

/// What the card says and offers for each choice.
struct HeroContent {
    enum Subtitle {
        case text(String)
        case countdown(Date, label: String)
    }

    enum Action {
        case open(Route)
        case dismissTimer(String)
    }

    struct Button: Identifiable {
        let title: String
        let symbol: String
        var prominent = false
        var iconOnly = false
        let action: Action
        var id: String { title }
    }

    let symbol: String
    let color: Color
    let kicker: String
    let title: String
    let subtitle: Subtitle?
    let buttons: [Button]
    let cardRoute: Route?

    @MainActor
    init(_ choice: PersoHeroChoice) {
        switch choice {
        case .resumeRun(let run):
            let route = Route.runner(.workout(guideID: run.guideID, session: run.session))
            symbol = "figure.run"
            color = .hub.domainSport
            kicker = TodayCopy.string("hero.run.kicker")
            title = TodayCopy.string("hero.run.title \(run.sessionName)")
            subtitle = run.steps > 0 ? .text(TodayCopy.string("hero.step \(run.step) \(run.steps)")) : nil
            buttons = [Button(title: TodayCopy.string("hero.resume"), symbol: "play.fill", prominent: true, action: .open(route))]
            cardRoute = route
        case .timer(let timer, let others):
            symbol = timer.done ? "bell.fill" : "timer"
            color = timer.done ? .hub.timerAlarm : .hub.domainRecipes
            kicker = timer.done ? TodayCopy.string("hero.timer.ringing") : TodayCopy.string("hero.timer.kicker")
            title = timer.label
            subtitle = timer.done
                ? .text(TodayCopy.string("hero.timer.done"))
                : .countdown(timer.end, label: others > 0 ? TodayCopy.string("hero.timer.others \(others)") : "")
            var list: [Button] = []
            if timer.done {
                list.append(Button(title: TodayCopy.string("hero.timer.stop"), symbol: "stop.fill", prominent: true, action: .dismissTimer(timer.key)))
            }
            list.append(Button(title: TodayCopy.string("hero.timer.all"), symbol: "timer", prominent: !timer.done, action: .open(.timers(.board))))
            buttons = list
            cardRoute = .timers(.board)
        case .resumeCooking(let cooking):
            let route = Route.recipes(.stepper(guideID: cooking.guideID, step: cooking.step - 1))
            symbol = "frying.pan"
            color = .hub.domainRecipes
            kicker = TodayCopy.string("hero.cooking.kicker")
            title = cooking.title
            subtitle = cooking.steps > 0 ? .text(TodayCopy.string("hero.cooking.step \(cooking.step) \(cooking.steps)")) : nil
            buttons = [Button(title: TodayCopy.string("hero.resume"), symbol: "play.fill", prominent: true, action: .open(route))]
            cardRoute = route
        case .meal(let moment):
            symbol = moment.symbolName
            color = .hub.domainMeals
            kicker = TodayCopy.string("hero.meal.kicker")
            title = TodayCopy.string("hero.meal.title \(moment.label)")
            subtitle = .text(TodayCopy.string("hero.meal.subtitle"))
            buttons = [
                Button(title: TodayCopy.string("today.meals.photo"), symbol: "camera.fill", prominent: true, action: .open(.meals(.new(day: nil, capture: .photo)))),
                Button(title: TodayCopy.string("hero.meal.text"), symbol: "pencil", iconOnly: true, action: .open(.meals(.new(day: nil, capture: .text)))),
            ]
            cardRoute = .meals(.day(nil))
        case .nextSession(let next):
            symbol = "figure.strengthtraining.traditional"
            color = .hub.domainSport
            kicker = TodayCopy.string("hero.next.kicker")
            title = next.estimate.map { TodayCopy.string("hero.next.title \(next.sessionName) \($0)") } ?? next.sessionName
            subtitle = .text(next.guideTitle)
            buttons = [
                Button(
                    title: TodayCopy.string("hero.start"), symbol: "play.fill", prominent: true,
                    action: .open(.runner(.workout(guideID: next.guideID, session: next.session))))
            ]
            cardRoute = .sport(.programme(guideID: next.guideID))
        }
    }
}

private struct AnyLabelStyle: LabelStyle {
    private let make: (Configuration) -> AnyView

    init(_ style: some LabelStyle) {
        make = { AnyView(style.makeBody(configuration: $0)) }
    }

    func makeBody(configuration: Configuration) -> some View {
        make(configuration)
    }
}

extension Array {
    fileprivate func heroElement(at index: Int) -> Element? {
        indices.contains(index) ? self[index] : nil
    }
}

private struct PersoHeroPreview: View {
    var body: some View {
        List {
            PersoHeroCard(choice: .nextSession(.init(guideID: "g", guideTitle: "Programme haut du corps", session: 1, sessionName: "Séance B", estimate: "~42 min")))
            PersoHeroCard(choice: .meal(.lunch))
            PersoHeroCard(choice: .resumeRun(.init(guideID: "g", session: 0, sessionName: "Séance A", step: 14, steps: 42, updated: .now)))
        }
        .listStyle(.plain)
        .previewEnvironment()
    }
}

#Preview("PersoHero") {
    PersoHeroPreview()
}

#Preview("PersoHero, sombre") {
    PersoHeroPreview()
        .preferredColorScheme(.dark)
}
