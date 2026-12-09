import Foundation
import HubCore

// Dev activity (`docs/hub-api.md` §7) and the overview built from everything (§5).

extension MockServer {
    func devRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        if parts.first == "accounts" || parts.first == "repos" { return try followedReposRoute(request, parts: parts) }
        let clock = db.clock
        let words: Set = [
            "prs", "ack-all", "read", "ack", "park", "reviews", "track", "builds", "issues", "approve", "merge",
            "checks", "rerun", "news",
        ]
        let id = parts.count > 1 ? parts[1] : ""
        switch (request.method, Self.shape(parts, words: words)) {
        case ("GET", ""):
            var dev = db.dev
            dev.sources = devSources()
            return .json(dev)

        case ("GET", "builds/*"):
            let build = try buildValue(id)
            if let detail = db.buildDetail, detail.build.id == id {
                var copy = detail
                copy.build = build
                return .json(copy)
            }
            return .json(BuildDetailOut(build: build, steps: [], stepsAvailable: false))

        case ("GET", "prs/*/checks/*"), ("GET", "prs/*/checks/rerun"):
            return .json(try checkJob(pr: id, check: parts[3]))

        case ("POST", "prs/ack-all"):
            let ackAll = try request.decode(AckAllRequest.self)
            let repo = ackAll.repo
            var changed: [PullRequest] = []
            for index in db.dev.prs.indices
            where db.dev.prs[index].repo == repo && db.dev.prs[index].attention
                && (ackAll.host == nil || db.dev.prs[index].host == ackAll.host) {
                db.dev.prs[index].ack = Self.ack(until: nil, note: nil, at: clock.now)
                Self.recompute(&db.dev.prs[index], clock: clock)
                changed.append(db.dev.prs[index])
            }
            return .json(PRsResponse(prs: changed))

        case ("POST", "prs/*/read"):
            return .json(PRResponse(pr: try readPR(id)))

        case ("POST", "news/read"):
            let ids = try Self.newsIDs(request.body)
            var answer = NewsReadResponse()
            for prID in ids.prs where db.dev.prs.contains(where: { $0.id == prID }) {
                answer.prs.append(try readPR(prID))
            }
            for issueID in ids.issues {
                guard let index = db.dev.issues.firstIndex(where: { $0.id == issueID }) else { continue }
                db.dev.issues[index].unread = 0
                db.dev.issues[index].changes = []
                answer.issues.append(db.dev.issues[index])
            }
            for buildID in ids.builds where db.dev.builds.contains(where: { $0.id == buildID }) {
                answer.builds.append(try ackBuild(buildID, note: nil))
            }
            return .json(answer)

        case ("PUT", "prs/*/ack"):
            let body = (try? request.decode(AckRequest.self)) ?? AckRequest()
            if let note = body.note, note.count > 200 { throw .invalid(field: "note", detail: "at most 200 characters") }
            let pr = try updatePR(id) { $0.ack = Self.ack(until: body.until, note: body.note ?? "", at: clock.now) }
            if let on = body.remind?.on {
                var reminder = Reminder(
                    id: newReminderID(title: pr.title), rev: db.nextHex(), space: .pro, state: .later,
                    title: "\(pr.repo) #\(pr.number) : \(pr.title)", on: on, group: pr.repo)
                clock.settle(&reminder)
                db.reminders.append(reminder)
            }
            return .json(PRResponse(pr: pr))

        case ("DELETE", "prs/*/ack"):
            return .json(PRResponse(pr: try updatePR(id) { $0.ack = nil }))

        case ("PUT", "prs/*/park"):
            let why = (try? request.decode(ParkRequest.self))?.why
            return .json(PRResponse(pr: try updatePR(id) { $0.parked = Self.parked(at: clock.now, why: why) }))

        case ("DELETE", "prs/*/park"):
            return .json(PRResponse(pr: try updatePR(id) { $0.parked = nil }))

        case ("DELETE", "prs/*"):
            db.dev.prs.remove(at: try prIndex(id))
            return .noContent

        case ("POST", "reviews/*/track"):
            guard let index = db.dev.reviews.firstIndex(where: { $0.id == id }) else { throw .notFound }
            let review = db.dev.reviews.remove(at: index)
            let object: [String: Any?] = [
                "id": "\(review.repo)-\(review.number)-\(db.nextHex(8))", "space": review.space.rawValue,
                "host": review.host.rawValue, "url": review.url, "repo": review.repo, "number": review.number,
                "title": review.title, "description": "", "status": review.host == .ado ? "active" : "open",
                "source": "", "target": "main", "conflicts": false, "waiting": "a review", "waiting_code": "review",
                "ci": "", "ci_state": "none", "checks": [], "votes": [], "changes": [], "unread": 0,
                "note": "review requested", "reviewed": false, "attention": false, "tone": "pending",
                "can_merge": false, "host_actions": review.hostActions, "updated": review.updated.map { Instant.format($0) },
                "checked": Instant.format(clock.now),
            ]
            guard let pr = MockDatabase.make(PullRequest.self, object) else { throw .badRequest(detail: "bad review") }
            db.dev.prs.append(pr)
            return .json(PRResponse(pr: pr), status: 201)

        case ("PUT", "builds/*/ack"):
            let note = (try? request.decode(BuildAckRequest.self))?.note
            return .json(BuildResponse(build: try ackBuild(id, note: note)))

        case ("DELETE", "builds/*/ack"):
            return .json(BuildResponse(build: try updateBuild(id) {
                $0.ack = nil
                $0.attention = $0.status == .failed
                $0.tone = $0.status == .failed ? .attention : $0.tone
            }))

        case ("POST", "issues/*/read"):
            guard let index = db.dev.issues.firstIndex(where: { $0.id == id }) else { throw .notFound }
            db.dev.issues[index].unread = 0
            db.dev.issues[index].changes = []
            return .json(IssueResponse(issue: db.dev.issues[index]))

        case ("DELETE", "issues/*"):
            guard let index = db.dev.issues.firstIndex(where: { $0.id == id }) else { throw .notFound }
            db.dev.issues.remove(at: index)
            return .noContent

        case ("DELETE", "issues"):
            guard let repo = request.value("repo"), repo.contains("/") else {
                throw .badRequest(detail: "repo is owner/name")
            }
            db.dev.issues.removeAll { "\($0.owner)/\($0.repo)" == repo }
            return .noContent

        // Host actions (§7.3)
        case ("POST", "prs/*/approve"):
            try checkHostAction(pr: id)
            return .json(PRResponse(pr: try updatePR(id) {
                $0.reviewed = true
                $0.votes.append(Self.vote("Sam", .approved))
            }))

        case ("POST", "prs/*/merge"):
            try checkHostAction(pr: id)
            let target = db.dev.prs[try prIndex(id)]
            guard target.canMerge else {
                throw .hostRefused(detail: "Not ready to merge: GitHub shows it waiting for \(target.waiting).")
            }
            return .json(PRResponse(pr: try updatePR(id) {
                $0.status = .merged
                $0.waitingCode = .merged
                $0.waiting = "nothing, merged"
                $0.canMerge = false
            }))

        case ("POST", "prs/*/checks/rerun"):
            try checkHostAction(pr: id)
            let name = try request.decode(RerunCheckRequest.self).name
            let pr = try updatePR(id) { pr in
                for index in pr.checks.indices where pr.checks[index].name == name {
                    pr.checks[index].state = .queued
                }
                pr.ciState = .running
                pr.ci = "CI running"
            }
            return .json(PRResponse(pr: pr), status: 202)

        case ("POST", "builds/*/rerun"):
            let build = try buildValue(id)
            guard build.host == .github else { throw .hostUnreachable }
            return .json(BuildResponse(build: try updateBuild(id) {
                $0.status = .queued
                $0.queued = clock.now
                $0.started = nil
                $0.ended = nil
                $0.attention = false
                $0.tone = .pending
            }), status: 202)

        default:
            throw .notFound
        }
    }

    // MARK: Helpers

    func devSources() -> Sources {
        db.dev.sources
    }

    private func prIndex(_ id: String) throws(APIError) -> Int {
        guard let index = db.dev.prs.firstIndex(where: { $0.id == id }) else { throw .notFound }
        return index
    }

    private func updatePR(_ id: String, _ change: (inout PullRequest) -> Void) throws(APIError) -> PullRequest {
        let index = try prIndex(id)
        change(&db.dev.prs[index])
        Self.recompute(&db.dev.prs[index], clock: db.clock)
        return db.dev.prs[index]
    }

    /// As the hub: reading empties the unread lines, so `changes` goes with them; a merged or
    /// closed PR's read ends its record.
    private func readPR(_ id: String) throws(APIError) -> PullRequest {
        let pr = try updatePR(id) {
            $0.unread = 0
            $0.changes = []
        }
        if pr.status.isFinal { db.dev.prs.removeAll { $0.id == id } }
        return pr
    }

    private func ackBuild(_ id: String, note: String?) throws(APIError) -> Build {
        let now = db.clock.now
        return try updateBuild(id) {
            $0.ack = Self.ack(until: nil, note: note ?? "", at: now)
            $0.attention = false
            $0.tone = .quiet
        }
    }

    /// The body of `POST /dev/news/read`: each field optional, a list of at most 100 ids, else
    /// `422` naming the field.
    static func newsIDs(_ body: Data?) throws(APIError) -> NewsReadRequest {
        let object: Any = body.flatMap { try? JSONSerialization.jsonObject(with: $0) } ?? [String: Any]()
        guard let fields = object as? [String: Any] else { throw .badRequest(detail: "a JSON object") }
        func ids(_ name: String) throws(APIError) -> [String] {
            guard let value = fields[name], !(value is NSNull) else { return [] }
            guard let list = value as? [String], list.count <= NewsReadRequest.limit else {
                throw .invalid(field: name, detail: "a list of at most \(NewsReadRequest.limit) ids")
            }
            return list
        }
        return NewsReadRequest(prs: try ids("prs"), issues: try ids("issues"), builds: try ids("builds"))
    }

    private func buildValue(_ id: String) throws(APIError) -> Build {
        guard let build = db.dev.builds.first(where: { $0.id == id }) else { throw .notFound }
        return build
    }

    private func updateBuild(_ id: String, _ change: (inout Build) -> Void) throws(APIError) -> Build {
        guard let index = db.dev.builds.firstIndex(where: { $0.id == id }) else { throw .notFound }
        change(&db.dev.builds[index])
        return db.dev.builds[index]
    }

    /// A check's job as the hub reads it from GitHub: the failed fixture for a failed check,
    /// the passed one otherwise, renamed after the check; a running check's job still runs.
    private func checkJob(pr id: String, check name: String) throws(APIError) -> CheckJob {
        let pr = db.dev.prs[try prIndex(id)]
        if pr.host == .ado {
            throw .server(status: 409, code: "not_github", detail: "The company's Azure DevOps is read by its PC only.")
        }
        guard let check = pr.checks.first(where: { $0.name == name }) else { throw .notFound }
        guard pr.readsJob(of: check) else {
            throw .server(status: 409, code: "not_github", detail: "Not a GitHub Actions job of this PR.")
        }
        let failed = check.state == .failed || check.state == .broken
        guard var job = failed ? db.failedJob : db.passedJob else { throw .notFound }
        job.check = check
        job.job.name = check.name
        job.job.url = check.link
        job.fetched = db.clock.now
        if check.state == .running || check.state == .queued {
            job.job.state = .running
            job.job.status = "in_progress"
            job.job.conclusion = nil
            job.job.completed = nil
            let running = job.steps.count / 2
            for index in job.steps.indices where index >= running {
                job.steps[index].state = index == running ? .running : .queued
                job.steps[index].completed = nil
                if index > running { job.steps[index].started = nil }
            }
        }
        return job
    }

    private func checkHostAction(pr id: String) throws(APIError) {
        let pr = db.dev.prs[try prIndex(id)]
        if pr.host == .ado { throw .hostUnreachable }
        if !pr.hostActions { throw .disabled(detail: "host actions are off") }
    }

    /// The attention and tone rules of §7.1, applied again after a write. An ack is valid
    /// through its `until` day, read on the mock's clock in the server's time zone.
    static func recompute(_ pr: inout PullRequest, clock: MockClock) {
        let needsUs = ["conflict_fix", "ci_requeue", "ci_fix", "changes_from_us"].contains(pr.waitingCode.rawValue)
        let humanComment = pr.unread > 0 && pr.changes.contains { $0.kind == .comment && !$0.bot }
        let acked = pr.ack.map { ack in ack.until.map { $0 >= clock.today } ?? true } ?? false
        pr.attention =
            (needsUs || pr.conflicts || humanComment) && pr.parked == nil && !acked && !pr.reviewed
            && !pr.status.isFinal
        pr.canMerge = pr.waitingCode == .merge && !pr.conflicts && !pr.status.isFinal
        if pr.status.isFinal || pr.parked != nil {
            pr.tone = .quiet
        } else if pr.attention {
            pr.tone = .attention
        } else if pr.canMerge {
            pr.tone = .ok
        } else {
            pr.tone = pr.waitingCode.tone == .pending ? .pending : .quiet
        }
    }

    static func ack(until: String?, note: String?, at: Date) -> Ack {
        MockDatabase.make(Ack.self, ["until": until, "note": note ?? "", "at": Instant.format(at)])!
    }

    static func parked(at: Date, why: String?) -> Parked {
        MockDatabase.make(Parked.self, ["at": Instant.format(at), "why": why])!
    }

    static func vote(_ reviewer: String, _ value: VoteValue) -> Vote {
        MockDatabase.make(Vote.self, ["reviewer": reviewer, "vote": value.rawValue])!
    }
}

// MARK: Answers built by the mock

struct AttentionOut: Encodable, Sendable {
    var kind: String
    var id: String
    var space: Space
    var title: String
    var ref: String?
    var reason: String
    var severity: Int
    var tone: Tone
    var host: DevHost?
    var at: Date?
    var unread: Bool
}

struct CountsOut: Encodable {
    var attention: Int
    var proAttention: Int
    var persoAttention: Int
}

struct TodayMealsOut: Encodable {
    var date: String
    var meals: Int
    var proteinG: Double
    var kcal: Double
    var targets: MealTargets
}

struct LastWorkoutOut: Encodable {
    var logId: String
    var day: String
    var guideTitle: String
    var session: String
}

struct TodayOut: Encodable {
    var remindersLater: [Reminder]
    var tasks: [AssistantTask]
    var meals: TodayMealsOut?
    var lastWorkout: LastWorkoutOut?
    /// Always written, `null` in Pro scope, as the server does.
    var workoutSchedule: WorkoutSchedule?

    enum CodingKeys: String, CodingKey {
        case remindersLater, tasks, meals, lastWorkout, workoutSchedule
    }

    func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(remindersLater, forKey: .remindersLater)
        try c.encode(tasks, forKey: .tasks)
        try c.encodeIfPresent(meals, forKey: .meals)
        try c.encodeIfPresent(lastWorkout, forKey: .lastWorkout)
        try c.encode(workoutSchedule, forKey: .workoutSchedule)
    }
}

struct OverviewOut: Encodable {
    var space: Scope
    var generatedAt: Date
    var counts: CountsOut
    var attention: [AttentionOut]
    var running: [AttentionOut]
    var news: [AttentionOut]
    var sinceYesterday: [AttentionOut]
    var ready: [AttentionOut]
    var today: TodayOut
    var recentSessions: [SessionSummary]
    var sources: Sources
}

struct BuildDetailOut: Encodable {
    var build: Build
    var steps: [BuildStep]
    var stepsAvailable: Bool
}
