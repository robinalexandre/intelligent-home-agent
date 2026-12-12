import Foundation
import HubAPI
import HubCore
import HubDesign
import HubStore

/// The live line under a hub row ("2 à traiter · 5 en attente") and its "needs you" count, which
/// the Mac sidebar shows too (DESIGN §3.3, §6.1, §7.1). Counts mean "needs you", never totals.
struct PlaceSummary: Equatable {
    enum Line: Equatable {
        /// The source has not answered yet: a redacted placeholder.
        case loading
        case text(String)
        /// No data to count (never loaded and failed): the place's quiet description.
        case about
    }

    var line: Line
    /// What the line becomes when it does not fit on one line ("3 repas · 64 g prot").
    var short: String?
    var count: Int = 0
    /// Journal alimentaire: protein then energy, as mini gauges on the hub row (DESIGN §7.1).
    var gauges: [HubCore.Gauge] = []
    /// Recettes and Guides leave the Perso hub when there are none (DESIGN §7.1).
    var isHidden = false

    /// "2 éléments à traiter", for VoiceOver.
    var spokenCount: String? {
        count > 0 ? ShellCopy.text("shell.summary.needs_you \(count)") : nil
    }
}

extension AppModel {
    /// A place the paired hub does not serve is hidden from the hubs and the sidebar.
    func summary(of place: Place, now: Date = HubClock.now) -> PlaceSummary {
        var summary = servedSummary(of: place, now: now)
        if !capabilities.offers(place) { summary.isHidden = true }
        return summary
    }

    private func servedSummary(of place: Place, now: Date) -> PlaceSummary {
        switch place {
        case .today:
            return PlaceSummary(line: .about, count: overview.state.value?.counts.attention ?? 0)

        case .pullRequests:
            return summarize(dev.state) { dev in
                let open = dev.prs.filter { $0.status.isOpen }
                let attention = open.filter(\.attention).count
                return PlaceSummary(
                    line: .text(Self.join([
                        attention > 0 ? ShellCopy.text("shell.summary.attention \(attention)") : nil,
                        open.count - attention > 0 ? ShellCopy.text("shell.summary.waiting \(open.count - attention)") : nil,
                    ], none: "shell.summary.prs.none")),
                    count: attention)
            }

        case .reviews:
            return summarize(dev.state) { dev in
                let count = dev.reviews.count
                return PlaceSummary(
                    line: .text(count > 0 ? ShellCopy.text("shell.summary.reviews \(count)") : ShellCopy.string("shell.summary.reviews.none")),
                    count: count)
            }

        case .pipelines:
            return summarize(dev.state) { dev in
                let running = dev.builds.filter { $0.status.isRunning }.count
                let failed = dev.builds.filter(\.attention).count
                if running == 0, failed == 0, let last = Self.lastRun(dev.builds, now: now) {
                    return PlaceSummary(line: .text(last))
                }
                return PlaceSummary(
                    line: .text(Self.join([
                        running > 0 ? ShellCopy.text("shell.summary.running \(running)") : nil,
                        failed > 0 ? ShellCopy.text("shell.summary.failed \(failed)") : nil,
                    ], none: "shell.summary.pipelines.none")),
                    count: failed)
            }

        case .issues:
            return summarize(dev.state) { dev in
                let updated = dev.issues.filter { $0.unread > 0 }.count
                return PlaceSummary(
                    line: .text(updated > 0 ? ShellCopy.text("shell.summary.issues \(updated)") : ShellCopy.string("shell.summary.issues.none")),
                    count: updated)
            }

        case .proReminders, .persoReminders:
            let space: Space = place == .proReminders ? .pro : .perso
            return summarize(reminders.state) { response in
                let mine = response.reminders.filter { $0.space == space }
                let due = mine.filter { $0.state == .due }.count
                let later = mine.filter { $0.state == .later }.count
                return PlaceSummary(
                    line: .text(Self.join([
                        due > 0 ? ShellCopy.text("shell.summary.now \(due)") : nil,
                        later > 0 ? ShellCopy.text("shell.summary.upcoming \(later)") : nil,
                    ], none: "shell.summary.reminders.none")),
                    count: due)
            }

        case .handoffs:
            return summarize(handoffs.state) { response in
                let open = response.handoffs.filter { $0.state == .open }
                let yours = open.filter(\.waitsForYou).count
                return PlaceSummary(
                    line: .text(Self.join([
                        yours > 0 ? ShellCopy.text("shell.summary.mine \(yours)") : nil,
                        open.isEmpty ? nil : ShellCopy.text("shell.summary.open \(open.count)"),
                    ], none: "shell.summary.handoffs.none")),
                    count: yours)
            }

        case .sessions:
            // A prompt or a question a session waits on needs you: it is the place's count.
            let waiting = sessionsRemote.isAvailable ? sessionsRemote.pending.count : 0
            var summary = summarize(sessions.state) { page in
                let latest = page.sessions
                    .filter { $0.kind == .interactive }
                    .max { ($0.lastAt ?? .distantPast) < ($1.lastAt ?? .distantPast) }
                guard let latest, let at = latest.lastAt else { return PlaceSummary(line: .about) }
                let name = latest.repo ?? latest.title ?? latest.machine
                return PlaceSummary(line: .text(ShellCopy.text("shell.summary.sessions.last \(name) \(RelativeAge().ago(at, now: now))")))
            }
            summary.count = waiting
            return summary

        case .knowledge:
            return summarize(knowledge.state) { response in
                let graph = response.graph
                return PlaceSummary(line: .text(Self.join([
                    ShellCopy.text("shell.summary.notes \(graph.counts.notes)"),
                    graph.clusters.isEmpty ? nil : ShellCopy.text("shell.summary.groups \(graph.clusters.count)"),
                ], none: "shell.place.knowledge.about")))
            }

        case .sport:
            return summarize(guides.state) { response in
                let programmes = response.guides.filter { $0.kind == .workout }.count
                guard programmes > 0 else { return PlaceSummary(line: .about) }
                var parts = [ShellCopy.text("shell.summary.programmes \(programmes)")]
                if let day = self.bothSpaces.value?.today.lastWorkout?.day {
                    parts.append(ShellCopy.text("shell.summary.last_workout \(Self.dayName(day, now: now))"))
                }
                return PlaceSummary(line: .text(parts.joined(separator: " · ")))
            }

        case .meals:
            return summarize(bothSpaces) { overview in
                guard let meals = overview.today.meals else { return PlaceSummary(line: .about) }
                return Self.meals(meals)
            }

        case .recipes, .guides:
            let kind: GuideKind = place == .recipes ? .recipe : .guide
            return summarize(guides.state) { response in
                let count = response.guides.filter { $0.kind == kind }.count
                let key: String.LocalizationValue = kind == .recipe ? "shell.summary.recipes \(count)" : "shell.summary.guides \(count)"
                return PlaceSummary(line: .text(ShellCopy.text(key)), isHidden: count == 0)
            }

        case .tasks:
            return summarize(bothSpaces) { overview in
                let today = overview.today.tasks.count
                return PlaceSummary(
                    line: .text(today > 0 ? ShellCopy.text("shell.summary.tasks \(today)") : ShellCopy.string("shell.summary.tasks.none")))
            }

        case .assistant, .places, .mails, .watches, .activity, .repos, .proProjects, .persoProjects:
            return PlaceSummary(line: .about)

        case .chat:
            // What waits for the user's go, in the app's thread and the other chats.
            let pending = chat.overview?.threads.reduce(0) { $0 + $1.pending } ?? chat.overview?.thread.pending ?? 0
            return PlaceSummary(line: .about, count: pending)

        case .timers:
            return PlaceSummary(line: .about, count: timers.board.timers.count)
        }
    }

    /// The overview of both spaces: Aujourd'hui's own while its scope is Tout, the hubs' copy
    /// otherwise.
    var bothSpaces: Loadable<Overview> {
        overview.scope == .all ? overview.state : placesOverview.state
    }

    /// "3 repas · 64 g de protéines", with the protein and energy gauges.
    private static func meals(_ meals: MealsToday) -> PlaceSummary {
        let gauges = [
            HubCore.Gauge(value: meals.proteinG, band: TargetBand(low: meals.targets.proteinG.low, high: meals.targets.proteinG.high)),
            HubCore.Gauge(value: meals.kcal, band: TargetBand(low: meals.targets.kcal.low, high: meals.targets.kcal.high)),
        ]
        if meals.meals == 0 { return PlaceSummary(line: .text(ShellCopy.string("shell.summary.meals.none")), gauges: gauges) }
        let protein = Int(meals.proteinG.rounded())
        return PlaceSummary(
            line: .text(ShellCopy.text("shell.summary.meals \(meals.meals) \(protein)")),
            short: ShellCopy.text("shell.summary.meals.short \(meals.meals) \(protein)"),
            gauges: gauges)
    }

    /// How long a loaded resource counts as fresh for the automatic loads (ARCHITECTURE §8).
    static let freshFor: TimeInterval = 60

    /// Reloads what a hub's rows summarise; each store keeps its cached value on screen. With
    /// `ifOlderThan`, the automatic loads (a hub appearing, the app coming back) skip what was
    /// fetched more recently. Nothing loads while the device is not paired.
    func refreshHub(_ space: Space?, ifOlderThan age: TimeInterval? = nil) async {
        guard !pairing.needsPairing else { return }
        let now = HubClock.now
        func due(_ fetchedAt: Date?, _ feature: HubFeature? = nil) -> Bool {
            // A feature `/about` leaves out (turned off on the hub) is not asked for.
            if let feature, capabilities.isTurnedOff(feature) { return false }
            guard let age, let fetchedAt else { return true }
            return now.timeIntervalSince(fetchedAt) >= age
        }
        await withTaskGroup(of: Void.self) { group in
            if due(overview.state.fetchedAt) { group.addTask { await self.overview.refresh(scope: self.scope) } }
            if scope != .all, due(placesOverview.state.fetchedAt) { group.addTask { await self.placesOverview.refresh(scope: .all) } }
            if due(knowledge.state.fetchedAt, .knowledge) { group.addTask { await self.knowledge.refresh() } }
            if due(reminders.state.fetchedAt, .reminders) { group.addTask { await self.reminders.refresh() } }
            if space != .perso {
                if due(dev.state.fetchedAt, .dev) { group.addTask { await self.dev.refresh() } }
                if due(handoffs.state.fetchedAt, .handoffs) { group.addTask { await self.handoffs.refresh() } }
                if due(sessions.state.fetchedAt, .sessions) { group.addTask { await self.sessions.refresh() } }
                if !capabilities.isTurnedOff(.sessionsRemote) { group.addTask { await self.sessionsRemote.refreshPending() } }
            }
            if space != .pro {
                if due(guides.state.fetchedAt, .guides) { group.addTask { await self.guides.refresh() } }
                if due(tasks.state.fetchedAt, .tasks) { group.addTask { await self.tasks.refresh() } }
            }
        }
        // A read that went through says the server is reachable again (ARCHITECTURE §5); the
        // flush reloads these lists once a queued write went through.
        if overview.state.error == nil {
            await flushOutbox()
            // Spotlight follows the lists (DESIGN §11.4), at most every ten minutes.
            if !mode.isMock { Task { await spotlight.reindex() } }
        }
    }

    /// Pull to refresh, the toolbar button, ⌘R: the server re-reads its sources (Azure DevOps
    /// excluded, only the Windows PC refreshes it), then everything reloads. The toast of
    /// DESIGN §4.4 says it, or says why it failed.
    func userRefresh(_ space: Space?) async {
        guard !pairing.needsPairing else { return }
        let sources = Source.known.filter { $0 != .ado }
        do {
            _ = try await repository.client.send(Routes.refresh(sources))
        } catch {
            await refreshHub(space)
            let failure = ErrorCase(refreshing: error)
            toasts.show(ToastItem(ErrorCopy.message(for: failure), symbol: ErrorCopy.symbol(for: failure), symbolColor: .hub.statusPending))
            return
        }
        await refreshHub(space)
        toasts.show(ToastItem(CommonCopy.refreshedWorkLater, symbol: "checkmark.circle", symbolColor: .hub.statusOk))
    }

    private func summarize<Value>(_ state: Loadable<Value>, _ make: (Value) -> PlaceSummary) -> PlaceSummary {
        if let value = state.value { return make(value) }
        // Unpaired, nothing loads: the quiet description rather than a placeholder forever.
        return PlaceSummary(line: state.error == nil && !pairing.needsPairing ? .loading : .about)
    }

    /// "Dernier : réussi il y a 20 min", from the run that ended last.
    private static func lastRun(_ builds: [Build], now: Date) -> String? {
        let ended = builds.compactMap { build in build.ended.map { (build, $0) } }
        guard let (build, at) = ended.max(by: { $0.1 < $1.1 }) else { return nil }
        let outcome: String
        switch build.status {
        case .succeeded: outcome = ShellCopy.string("shell.summary.run.succeeded")
        case .partiallySucceeded: outcome = ShellCopy.string("shell.summary.run.partial")
        case .failed: outcome = ShellCopy.string("shell.summary.run.failed")
        case .canceled: outcome = ShellCopy.string("shell.summary.run.canceled")
        case .queued, .running, .unknown: return nil
        }
        return ShellCopy.text("shell.summary.pipelines.last \(outcome) \(RelativeAge().ago(at, now: now))")
    }

    private static func join(_ parts: [String?], none: String) -> String {
        let shown = parts.compactMap { $0 }
        return shown.isEmpty ? ShellCopy.string(none) : shown.joined(separator: " · ")
    }

    /// "mardi", "hier", "aujourd'hui", or "le 12 nov." past a week.
    private static func dayName(_ day: LocalDay, now: Date) -> String {
        let today = LocalDay(now, in: .current)
        let days = day.days(until: today)
        switch days {
        case 0: return ShellCopy.string("shell.day.today")
        case 1: return ShellCopy.string("shell.day.yesterday")
        case 2..<7: return day.noon(in: .current).formatted(.dateTime.weekday(.wide).locale(.hub))
        default: return day.noon(in: .current).formatted(.dateTime.day().month(.abbreviated).locale(.hub))
        }
    }
}

extension PRStatus {
    fileprivate var isOpen: Bool { self == .open || self == .active }
}

extension ErrorCase {
    /// Why `POST /refresh` failed, as the toast says it.
    fileprivate init(refreshing error: APIError) {
        switch error {
        case .offline: self = .offline
        case .timedOut, .server, .transport: self = .server(lastSync: nil)
        case .upstream: self = .upstream(dataFrom: nil)
        case .rateLimited: self = .rateLimited
        case .unauthorized: self = .unauthorized
        case .hostUnreachable: self = .hostUnreachable
        case .hostRefused(let detail): self = .hostRefused(detail: detail)
        case .nameTaken: self = .nameTaken
        default: self = .unknown
        }
    }
}
