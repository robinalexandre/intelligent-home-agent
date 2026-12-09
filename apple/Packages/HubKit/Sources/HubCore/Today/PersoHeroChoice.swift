import Foundation

/// The one card `PersoHero` shows (DESIGN §7.1), first match wins: a run to resume, a timer,
/// a cooking stepper to resume, a meal not noted yet in its window, the next session (only in a
/// planned session's window, on a server that plans them).
public enum PersoHeroChoice: Hashable, Sendable {
    /// "Reprendre · Séance A", "étape 14 sur 42".
    case resumeRun(SavedRun)
    /// The soonest or ringing timer, and how many others run.
    case timer(KitchenTimer, others: Int)
    /// "Reprendre pas à pas · étape 4 sur 9".
    case resumeCooking(SavedCooking)
    /// "Déjeuner ?", inside the lunch window with no lunch noted.
    case meal(Moment)
    /// "Séance B · ~42 min", the session after the last one done.
    case nextSession(NextSession)

    /// The hub feature the card leads to; `nil` for a kitchen timer, the app's own. A card of a
    /// feature turned off on the hub is not shown.
    public var feature: HubFeature? {
        switch self {
        case .resumeRun, .resumeCooking, .nextSession: .guides
        case .meal: .meals
        case .timer: nil
        }
    }

    public struct SavedRun: Hashable, Sendable {
        public var guideID: String
        public var session: Int
        public var sessionName: String
        /// 1-based, as read.
        public var step: Int
        public var steps: Int
        public var updated: Date

        public init(guideID: String, session: Int, sessionName: String, step: Int, steps: Int, updated: Date) {
            self.guideID = guideID
            self.session = session
            self.sessionName = sessionName
            self.step = step
            self.steps = steps
            self.updated = updated
        }
    }

    public struct SavedCooking: Hashable, Sendable {
        public var guideID: String
        public var title: String
        /// 1-based, as read.
        public var step: Int
        public var steps: Int

        public init(guideID: String, title: String, step: Int, steps: Int) {
            self.guideID = guideID
            self.title = title
            self.step = step
            self.steps = steps
        }
    }

    public struct NextSession: Hashable, Sendable {
        public var guideID: String
        public var guideTitle: String
        public var session: Int
        public var sessionName: String
        /// "~42 min", when the programme is loaded.
        public var estimate: String?

        public init(guideID: String, guideTitle: String, session: Int, sessionName: String, estimate: String? = nil) {
            self.guideID = guideID
            self.guideTitle = guideTitle
            self.session = session
            self.sessionName = sessionName
            self.estimate = estimate
        }
    }

    /// What the hero is chosen from. `mealsLogged` is nil while today's journal is unknown, so
    /// the meal prompt never shows on a guess.
    public struct Inputs: Hashable, Sendable {
        public var savedRun: SavedRun?
        public var timers: TimerBoard
        public var cooking: SavedCooking?
        public var localTime: LocalTime
        public var mealsLogged: Set<Moment>?
        public var nextSession: NextSession?
        /// The next session shows only when the planned sessions allow it now.
        public var sessionGate: SessionGate
        public var now: Date

        public init(
            savedRun: SavedRun? = nil, timers: TimerBoard = TimerBoard(), cooking: SavedCooking? = nil,
            localTime: LocalTime, mealsLogged: Set<Moment>? = nil, nextSession: NextSession? = nil,
            sessionGate: SessionGate = .always, now: Date = HubClock.now
        ) {
            self.savedRun = savedRun
            self.timers = timers
            self.cooking = cooking
            self.localTime = localTime
            self.mealsLogged = mealsLogged
            self.nextSession = nextSession
            self.sessionGate = sessionGate
            self.now = now
        }
    }

    public static func choose(_ inputs: Inputs) -> PersoHeroChoice? {
        if let run = inputs.savedRun, inputs.now.timeIntervalSince(run.updated) < RunState.lifetime {
            return .resumeRun(run)
        }
        if let timer = inputs.timers.ringing.first ?? inputs.timers.mostUrgent(at: inputs.now) {
            return .timer(timer, others: inputs.timers.timers.count - 1)
        }
        if let cooking = inputs.cooking {
            return .resumeCooking(cooking)
        }
        if let moment = Moment.window(at: inputs.localTime), let logged = inputs.mealsLogged, !logged.contains(moment) {
            return .meal(moment)
        }
        guard inputs.sessionGate.allows(at: inputs.now) else { return nil }
        return inputs.nextSession.map { .nextSession($0) }
    }

    /// The session after `last` in a programme's order, back to the first after the last one;
    /// the first when nothing was done yet or `last` is no longer in the programme.
    public static func nextSessionIndex(after last: String?, in sessions: [String]) -> Int? {
        guard !sessions.isEmpty else { return nil }
        guard let last, let index = sessions.firstIndex(of: last) else { return 0 }
        return (index + 1) % sessions.count
    }
}
