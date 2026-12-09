import Foundation
import HubCore

// `GET /overview` (`docs/hub-api.md` §5), with the rules of `hub_overview.py` applied to the
// mock's items, so Today, the widgets and the menu bar look in mock mode as the server makes them.

extension MockServer {
    func overviewRoute(_ request: MockRequest) throws(APIError) -> MockResponse {
        guard request.method == "GET", request.segments.count == 1 else { throw .notFound }
        let scope = try request.space()
        let clock = db.clock
        var lists = devSections()
        let notes = noteSections()
        lists.attention += notes.attention
        lists.running += notes.running
        lists.news += notes.news
        let inScope = { (item: AttentionOut) in scope.contains(item.space) }
        let attention = Self.byRank(lists.attention.filter(inScope))

        let today = clock.today
        let showPerso = scope != .pro
        let mealsToday = db.meals.filter { $0.date.description == today }
        let estimated = mealsToday.compactMap { $0.estimate }
        let lastLog = db.logs.max { ($0.startedAt ?? .distantPast) < ($1.startedAt ?? .distantPast) }
        let todayBlock = TodayOut(
            remindersLater: notes.later.filter { scope.contains($0.space) },
            tasks: tasksToday().filter { scope.contains($0.space) },
            meals: showPerso
                ? TodayMealsOut(
                    date: today, meals: mealsToday.count, proteinG: estimated.reduce(0) { $0 + $1.proteinG },
                    kcal: estimated.reduce(0) { $0 + $1.kcal }, targets: db.targets)
                : nil,
            lastWorkout: showPerso
                ? lastLog.map {
                    LastWorkoutOut(logId: $0.id, day: $0.day.description, guideTitle: $0.guideTitle, session: $0.session)
                } : nil,
            workoutSchedule: showPerso ? workoutSchedule() : nil)

        let recentSessions = scope.contains(.pro)
            ? Array(
                db.sessions.filter { $0.kind == .interactive }
                    .sorted { ($0.lastAt ?? .distantPast) > ($1.lastAt ?? .distantPast) }.prefix(3))
            : []

        let overview = OverviewOut(
            // To the minute, as the hub: an unchanged overview keeps its ETag within the minute.
            space: scope, generatedAt: clock.calendar.dateInterval(of: .minute, for: clock.now)?.start ?? clock.now,
            counts: CountsOut(
                attention: attention.count, proAttention: lists.attention.filter { $0.space == .pro }.count,
                persoAttention: lists.attention.filter { $0.space == .perso }.count),
            attention: attention,
            running: Self.newest(lists.running.filter(inScope)),
            news: Self.newest(lists.news.filter(inScope)),
            sinceYesterday: Self.newest(lists.sinceYesterday.filter(inScope)),
            ready: lists.ready.filter(inScope), today: todayBlock,
            recentSessions: recentSessions,
            sources: Sources(
                github: devSources().github, ado: devSources().ado, notes: db.notesSource,
                sessions: sessionsFreshness()))
        return .json(overview)
    }

    /// Every "À traiter" item, both spaces, ranked: what the menu bar and the badge count.
    func attentionItems() -> [AttentionOut] {
        Self.byRank(devSections().attention + noteSections().attention)
    }

    // MARK: Dev activity (`dev_sections`)

    struct OverviewLists {
        var attention: [AttentionOut] = []
        var running: [AttentionOut] = []
        var news: [AttentionOut] = []
        var sinceYesterday: [AttentionOut] = []
        var ready: [AttentionOut] = []
    }

    private static let attentionCodes: Set = ["conflict_fix", "ci_requeue", "ci_fix", "changes_from_us"]
    private static let finalCodes: Set = ["merged", "completed", "abandoned", "closed"]
    private static let mergedWords: Set = ["merged", "completed"]
    /// How long a run that succeeded stays in "Nouveautés" (`RUN_NEWS`).
    private static let runNews: TimeInterval = 2 * 3600

    func devSections() -> OverviewLists {
        let clock = db.clock
        var lists = OverviewLists()
        for pr in db.dev.prs {
            if pr.attention {
                lists.attention.append(prItem(pr, reason: Self.attentionReason(pr), tone: .attention, severity: 2))
            } else if !pr.changes.isEmpty, let reason = Self.newsReason(pr.changes) ?? Self.endedReason(pr) {
                lists.news.append(prItem(pr, reason: reason, tone: pr.tone))
            }
            if pr.canMerge && pr.parked == nil {
                lists.ready.append(prItem(pr, reason: "merge", tone: .ok))
            }
        }
        let latest = Self.latestRuns(db.dev.builds)
        for build in db.dev.builds {
            if build.attention {
                lists.attention.append(buildItem(build, reason: "run_failed", tone: .attention, severity: 3))
            } else if build.status.isRunning && !build.stale {
                lists.running.append(buildItem(build, reason: "running", tone: .pending))
            } else if latest.contains(build.id), isRunNews(build) {
                lists.news.append(buildItem(build, reason: "run_done", tone: .ok))
            }
        }
        for review in db.dev.reviews {
            lists.attention.append(
                AttentionOut(
                    kind: "review", id: review.id, space: review.space, title: review.title,
                    ref: "\(review.repo) #\(review.number)", reason: "review_requested", severity: 4, tone: .pending,
                    host: review.host, at: review.updated, unread: false))
        }
        for issue in db.dev.issues where !issue.changes.isEmpty {
            let kinds = Set(issue.changes.map(\.kind))
            let closed = issue.changes.contains { $0.text.hasPrefix("closed") }
            let reason = kinds.contains(.comment) ? "commented" : closed ? "closed" : "updated"
            lists.news.append(
                AttentionOut(
                    kind: "issue", id: issue.id, space: issue.space, title: issue.title,
                    ref: "\(issue.owner)/\(issue.repo)#\(issue.number)", reason: reason, severity: 0, tone: .pending,
                    host: .github, at: issue.updated, unread: true))
        }
        let yesterday = clock.date(local: clock.day(clock.today, plus: -1)) ?? .distantPast
        for pr in db.dev.recent {
            guard let ended = pr.ended, ended >= yesterday else { continue }
            lists.sinceYesterday.append(
                AttentionOut(
                    kind: "pr", id: pr.id, space: pr.space, title: pr.title, ref: "\(pr.repo) #\(pr.number)",
                    reason: pr.status.isMerged ? "merged" : "closed", severity: 0, tone: .quiet, host: pr.host,
                    at: pr.ended, unread: false))
        }
        return lists
    }

    private func prItem(_ pr: PullRequest, reason: String, tone: Tone, severity: Int = 0) -> AttentionOut {
        AttentionOut(
            kind: "pr", id: pr.id, space: pr.space, title: pr.title, ref: "\(pr.repo) #\(pr.number)", reason: reason,
            severity: severity, tone: tone, host: pr.host, at: pr.updated ?? pr.checked, unread: pr.unread > 0)
    }

    private func buildItem(_ build: Build, reason: String, tone: Tone, severity: Int = 0) -> AttentionOut {
        AttentionOut(
            kind: "build", id: build.id, space: build.space, title: build.pipeline,
            ref: build.branch.isEmpty ? build.repo : "\(build.repo) · \(build.branch)", reason: reason,
            severity: severity, tone: tone, host: build.host, at: build.ended ?? build.started ?? build.queued,
            unread: false)
    }

    private static func attentionReason(_ pr: PullRequest) -> String {
        if attentionCodes.contains(pr.waitingCode.rawValue) { return pr.waitingCode.rawValue }
        return pr.conflicts ? "conflict_fix" : "unread_comment"
    }

    /// What a PR's unread changes say, the most telling first; nil for CI steps alone.
    private static func newsReason(_ changes: [Change]) -> String? {
        let statuses = changes.filter { $0.kind == .status }.map { change in
            change.text.range(of: " -> ", options: .backwards).map { String(change.text[$0.upperBound...]) } ?? change.text
        }
        if statuses.contains(where: mergedWords.contains) { return "merged" }
        if statuses.contains(where: finalCodes.contains) { return "closed" }
        let kinds = Set(changes.map(\.kind))
        if kinds.contains(.vote) { return "voted" }
        if kinds.contains(.ciGreen) { return "ci_green" }
        if kinds.contains(.comment) { return "commented" }
        return nil
    }

    /// A merged or closed PR is news whatever changed on it.
    private static func endedReason(_ pr: PullRequest) -> String? {
        guard finalCodes.contains(pr.waitingCode.rawValue) else { return nil }
        return pr.status.isMerged ? "merged" : "closed"
    }

    /// The newest ended run of each pipeline (host, repo, pipeline), by id.
    private static func latestRuns(_ builds: [Build]) -> Set<String> {
        var newest: [String: Build] = [:]
        for build in builds where !build.status.isRunning {
            guard let ended = build.ended else { continue }
            let key = "\(build.host.rawValue)\u{0}\(build.repo)\u{0}\(build.pipeline)"
            if let known = newest[key], let knownEnded = known.ended, knownEnded >= ended { continue }
            newest[key] = build
        }
        return Set(newest.values.map(\.id))
    }

    /// A run that succeeded, until it is acked ("Marquer comme lu").
    private func isRunNews(_ build: Build) -> Bool {
        guard [.succeeded, .partiallySucceeded].contains(build.status), !build.stale, build.ack == nil,
            let ended = build.ended
        else {
            return false
        }
        return db.clock.now.timeIntervalSince(ended) <= Self.runNews
    }

    // MARK: Reminders, handoffs and tasks (`note_sections`, `tasks_today`)

    struct NoteLists {
        var attention: [AttentionOut] = []
        var running: [AttentionOut] = []
        var news: [AttentionOut] = []
        var later: [Reminder] = []
    }

    func noteSections() -> NoteLists {
        let clock = db.clock
        var lists = NoteLists()
        var later: [(String, Reminder)] = []
        for reminder in db.reminders where reminder.state != .past {
            if reminder.state == .due {
                let at = reminder.every != nil
                    ? clock.date(local: "\(clock.today) \(clock.firstTime(on: reminder.on, times: reminder.times))")
                    : clock.date(local: reminder.on)
                lists.attention.append(
                    AttentionOut(
                        kind: "reminder", id: reminder.id, space: reminder.space, title: reminder.title,
                        ref: Self.present(reminder.group) ?? Self.present(reminder.where)?.split(separator: "/").last.map(String.init),
                        reason: "due", severity: 5, tone: .attention, host: nil, at: at, unread: false))
            } else if reminder.state == .later,
                let upcoming = clock.upcoming(
                    on: reminder.on, until: reminder.until, every: reminder.every, times: reminder.times,
                    done: reminder.done),
                upcoming.hasPrefix(clock.today)
            {
                later.append((upcoming, reminder))
            }
        }
        lists.later = later.sorted { ($0.0, $0.1.title) < ($1.0, $1.1.title) }.map(\.1)
        let mine = (db.devices.first(where: \.isMe)?.machine ?? "iphone").lowercased()
        for handoff in db.handoffs where handoff.state == .open {
            let at: Date?
            let reason: String
            let tone: Tone
            let severity: Int
            if let run = handoff.run, !run.isEmpty {
                switch handoff.status {
                case .needsYou: (reason, tone, severity) = ("needs_you", .attention, 1)
                case .failed: (reason, tone, severity) = ("failed", .attention, 1)
                case .done: (reason, tone, severity) = ("run_done", .ok, 0)
                case .running: (reason, tone, severity) = ("running", .pending, 0)
                default: continue
                }
                at = clock.date(local: (handoff.status == .running ? handoff.started : handoff.ended) ?? "")
            } else if (handoff.from ?? "").lowercased() != mine {
                (reason, tone, severity, at) = ("open_elsewhere", .pending, 6, nil)
            } else {
                continue
            }
            let item = AttentionOut(
                kind: "handoff", id: handoff.id, space: handoff.space, title: handoff.title,
                ref: Self.present(handoff.repo)?.split(separator: "/").last.map(String.init), reason: reason,
                severity: severity, tone: tone, host: nil, at: at ?? clock.date(local: handoff.date ?? ""), unread: false)
            switch reason {
            case "run_done": lists.news.append(item)
            case "running": lists.running.append(item)
            default: lists.attention.append(item)
            }
        }
        return lists
    }

    /// The tasks the assistants run today, by time then title: due now (at its first time), or
    /// coming later today.
    func tasksToday() -> [AssistantTask] {
        let clock = db.clock
        var found: [(String, AssistantTask)] = []
        for task in db.tasks where task.state != .past {
            if task.state == .due {
                found.append((clock.firstTime(on: task.on, times: task.times), task))
            } else if let upcoming = clock.upcoming(
                on: task.on, until: task.until, every: task.every, times: task.times, done: task.done),
                upcoming.hasPrefix(clock.today)
            {
                found.append((upcoming.count > 10 ? String(upcoming.dropFirst(11).prefix(5)) : "00:00", task))
            }
        }
        return found.sorted { ($0.0, $0.1.title) < ($1.0, $1.1.title) }.map(\.1)
    }

    // MARK: Order

    /// `_by_rank`: severity, then the dated before the undated, oldest first; ties keep their order.
    static func byRank(_ items: [AttentionOut]) -> [AttentionOut] {
        items.enumerated().sorted { a, b in
            let left = (a.element.severity, a.element.at == nil ? 1 : 0, a.element.at ?? .distantPast)
            let right = (b.element.severity, b.element.at == nil ? 1 : 0, b.element.at ?? .distantPast)
            if left != right { return left < right }
            return a.offset < b.offset
        }.map(\.element)
    }

    /// `_newest`: the latest first, the undated last; ties keep their order.
    static func newest(_ items: [AttentionOut]) -> [AttentionOut] {
        items.enumerated().sorted { a, b in
            let left = a.element.at ?? .distantPast
            let right = b.element.at ?? .distantPast
            if left != right { return left > right }
            return a.offset < b.offset
        }.map(\.element)
    }

    private static func present(_ value: String?) -> String? {
        guard let value, !value.isEmpty, value.lowercased() != "none" else { return nil }
        return value
    }
}
