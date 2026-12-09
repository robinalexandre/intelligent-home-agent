import Foundation
import HubCore

// Reminders, handoffs and assistant tasks (`docs/hub-api.md` §6).

extension MockServer {
    func remindersRoute(_ request: MockRequest, parts: [String], ifMatch: String?) throws(APIError) -> MockResponse {
        let clock = db.clock
        switch (request.method, parts.count, parts.last) {
        case ("GET", 0, _):
            let space = try request.space()
            let includePast = request.value("include") == "past"
            let list = db.reminders
                .filter { space.contains($0.space) && (includePast || $0.state != .past) }
                .sorted(by: Self.reminderOrder)
            return .json(ReminderListOut(reminders: list, groups: db.reminderGroups, sources: Sources(notes: db.notesSource)))

        case ("POST", 0, _):
            let draft = try request.decode(ReminderForm.self)
            try Self.validate(draft)
            let space = draft.space ?? (db.settings.proGroups.contains(draft.group?.lowercased() ?? "") ? .pro : .perso)
            var reminder = Reminder(
                id: newReminderID(title: draft.title), rev: db.nextHex(), space: space, state: .later,
                title: draft.title, on: draft.on, until: draft.until, every: draft.every,
                times: draft.every == nil ? nil : draft.times, group: draft.group, details: Self.shownDetails(draft))
            clock.settle(&reminder)
            db.reminders.append(reminder)
            if let group = draft.group, !db.reminderGroups.contains(group) { db.reminderGroups.append(group) }
            db.touchNotes()
            return .json(ReminderResponse(reminder: reminder), status: 201)

        case ("GET", 1, let id?):
            return .json(ReminderResponse(reminder: try reminder(id)))

        case ("PUT", 1, let id?):
            let index = try reminderIndex(id)
            let current = db.reminders[index]
            try Self.checkRev(ifMatch, current: current, rev: current.rev)
            guard current.editable else { throw .invalid(field: nil, detail: "change it on a computer") }
            let draft = try request.decode(ReminderForm.self)
            try Self.validate(draft)
            var updated = current
            updated.title = draft.title
            updated.on = draft.on
            updated.until = draft.until
            updated.every = draft.every
            updated.times = draft.every == nil ? nil : draft.times
            if draft.every == nil { updated.done = nil }
            updated.group = draft.group
            updated.details = Self.shownDetails(draft)
            if let space = draft.space { updated.space = space }
            clock.settle(&updated)
            updated.rev = db.nextHex()
            db.reminders[index] = updated
            db.touchNotes()
            return .json(ReminderResponse(reminder: updated))

        case ("DELETE", 1, let id?):
            db.reminders.remove(at: try reminderIndex(id))
            db.touchNotes()
            return .noContent

        case ("POST", 2, "done"):
            let index = try reminderIndex(parts[0])
            let stop = (try? request.decode(ReminderDone.self))?.stop ?? false
            var reminder = db.reminders[index]
            if reminder.every != nil, !stop {
                reminder.done = clock.today
                clock.settle(&reminder)
            } else {
                reminder.state = .past
                reminder.closed = clock.nowStamp
                reminder.next = nil
            }
            reminder.rev = db.nextHex()
            db.reminders[index] = reminder
            db.touchNotes()
            return .json(ReminderResponse(reminder: reminder))

        case ("POST", 2, "snooze"):
            let index = try reminderIndex(parts[0])
            let body = try request.decode(ReminderSnooze.self)
            guard clock.date(local: body.on) != nil else { throw .invalid(field: "on", detail: "malformed day") }
            var reminder = db.reminders[index]
            reminder.on = body.on
            clock.settle(&reminder)
            reminder.rev = db.nextHex()
            db.reminders[index] = reminder
            db.touchNotes()
            return .json(ReminderResponse(reminder: reminder))

        case ("POST", 2, "restore"):
            let index = try reminderIndex(parts[0])
            var reminder = db.reminders[index]
            reminder.closed = nil
            reminder.state = .later
            clock.settle(&reminder)
            reminder.rev = db.nextHex()
            db.reminders[index] = reminder
            db.touchNotes()
            return .json(ReminderResponse(reminder: reminder))

        default:
            throw .notFound
        }
    }

    func handoffsRoute(_ request: MockRequest, parts: [String], ifMatch: String?) throws(APIError) -> MockResponse {
        let clock = db.clock
        switch (request.method, parts.count, parts.last) {
        case ("GET", 0, _):
            let includeDone = request.value("include") == "done"
            let list = db.handoffs.filter { includeDone || $0.state == .open }.sorted { ($0.date ?? "") > ($1.date ?? "") }
            return .json(HandoffListOut(handoffs: list, repos: db.handoffRepos, sources: Sources(notes: db.notesSource)))

        case ("POST", 1, "draft"):
            let body = try request.decode(HandoffDraftRequest.self)
            return .json(try draft(for: body))

        case ("POST", 0, _):
            let new = try request.decode(NewHandoff.self)
            guard !new.title.trimmingCharacters(in: .whitespaces).isEmpty else {
                throw .invalid(field: "title", detail: "title is required")
            }
            guard !new.goal.isEmpty else { throw .invalid(field: "goal", detail: "goal is required") }
            guard !new.nextSteps.isEmpty else { throw .invalid(field: "next_steps", detail: "next_steps is required") }
            var body = "## Goal\n\(new.goal)"
            if let stands = new.whereItStands, !stands.isEmpty { body += "\n\n## Where it stands\n\(stands)" }
            body += "\n\n## Next steps\n\(new.nextSteps)"
            let object: [String: Any?] = [
                "id": Self.unique("\(clock.today)-\(Self.slug(new.title))", taken: Set(db.handoffs.map(\.id))),
                "rev": db.nextHex(), "space": (new.space ?? .pro).rawValue,
                "state": "open", "title": new.title, "from": "iphone", "date": clock.nowStamp, "repo": new.repo,
                "branch": new.branch, "for": new.for, "scope": new.scope?.rawValue ?? (new.run != nil ? "read" : nil),
                "run": new.run, "signed": new.run != nil, "editable": new.run == nil,
                "launchable": new.run != "now", "waits_for_you": false, "body": body,
            ]
            guard let handoff = MockDatabase.make(Handoff.self, object) else { throw .badRequest(detail: "bad handoff") }
            db.handoffs.append(handoff)
            if let repo = new.repo, !db.handoffRepos.contains(repo) { db.handoffRepos.append(repo) }
            db.touchNotes()
            return .json(HandoffResponse(handoff: handoff), status: 201)

        case ("GET", 1, let id?):
            return .json(HandoffResponse(handoff: db.handoffs[try handoffIndex(id)]))

        case ("PUT", 1, let id?):
            let index = try handoffIndex(id)
            let current = db.handoffs[index]
            guard current.run == nil else { throw .runsByItself }
            try Self.checkRev(ifMatch, current: current, rev: current.rev)
            let edit = try request.decode(HandoffEdit.self)
            guard !edit.title.isEmpty else { throw .invalid(field: "title", detail: "title is required") }
            return .json(HandoffResponse(handoff: updateHandoff(index) { $0.title = edit.title; $0.body = edit.body }))

        case ("DELETE", 1, let id?):
            db.handoffs.remove(at: try handoffIndex(id))
            db.touchNotes()
            return .noContent

        case ("POST", 2, "done"):
            let index = try handoffIndex(parts[0])
            return .json(HandoffResponse(handoff: updateHandoff(index) {
                $0.state = .done
                $0.closed = clock.nowStamp
                $0.waitsForYou = false
            }))

        case ("POST", 2, "cancel"):
            let index = try handoffIndex(parts[0])
            return .json(HandoffResponse(handoff: updateHandoff(index) {
                $0.state = .canceled
                $0.closed = clock.nowStamp
                $0.waitsForYou = false
            }))

        case ("POST", 2, "restore"):
            let index = try handoffIndex(parts[0])
            return .json(HandoffResponse(handoff: updateHandoff(index) {
                $0.state = .open
                $0.closed = nil
            }))

        // As the hub: a plain note, or one set for later that has not started, gets its computer
        // and its run, signed; without `run` it no longer runs by itself.
        case ("POST", 2, "launch"):
            let index = try handoffIndex(parts[0])
            let current = db.handoffs[index]
            guard current.state == .open, current.launchable else { throw .runsByItself }
            try Self.checkRev(ifMatch, current: current, rev: current.rev)
            let launch = try request.decode(HandoffLaunch.self)
            if launch.run != nil, launch.for == nil {
                throw .invalid(field: "for", detail: "A handoff that runs by itself names its computer (for).")
            }
            if let run = launch.run, run != "now", LocalMoment(run) == nil {
                throw .invalid(field: "run", detail: #"run is "now", "YYYY-MM-DD HH:MM" or absent."#)
            }
            return .json(HandoffResponse(handoff: updateHandoff(index) {
                $0.for = launch.for
                $0.run = launch.run
                if let scope = launch.scope {
                    $0.scope = scope
                } else if launch.run != nil, $0.scope == nil {
                    $0.scope = .read
                }
                $0.signed = launch.run != nil
                $0.editable = launch.run == nil
                $0.launchable = launch.run == nil || launch.run != "now"
            }))

        // As the hub: a run it signed that came back asking or failed is signed again with the new
        // scope, repo or branch and queued, the change on a reply line; another checkout goes on
        // under a new id and the old note is closed (docs §6.2 "Another scope").
        case ("POST", 2, "scope"):
            let index = try handoffIndex(parts[0])
            let current = db.handoffs[index]
            guard current.state == .open else { throw .notFound }
            try Self.checkRev(ifMatch, current: current, rev: current.rev)
            let rescope = try request.decode(HandoffRescope.self)
            guard rescope.scope != nil || rescope.repo != nil || rescope.branch != nil else {
                throw .invalid(field: "scope", detail: "Give the scope, the repo or the branch the run needs.")
            }
            guard current.rescopable else {
                throw .server(status: 409, code: "not_rescopable", detail: "Only a run the hub signed that came back runs again.")
            }
            let old = current.scope ?? .edit
            let scope = rescope.scope ?? old
            guard scope != .unknown, scope != .review else {
                throw .invalid(field: "scope", detail: "scope is one of read, edit, push, ops.")
            }
            let oldRepo = current.repo ?? "none"
            let oldBranch = current.branch ?? "none"
            let repo = rescope.repo ?? oldRepo
            let branch = rescope.branch ?? (repo == oldRepo ? oldBranch : "none")
            guard (scope, repo, branch) != (old, oldRepo, oldBranch) else {
                throw .invalid(field: rescope.scope != nil ? "scope" : "repo", detail: "This handoff already runs with these settings.")
            }
            let words = (rescope.text ?? "").split(whereSeparator: \.isWhitespace).joined(separator: " ")
            var changes: [String] = []
            if repo != oldRepo { changes.append("le dépôt \(repo) au lieu de \(oldRepo)") }
            if branch != oldBranch { changes.append("la branche \(branch) au lieu de \(oldBranch)") }
            if scope != old { changes.append("la portée \(scope.rawValue) au lieu de \(old.rawValue)") }
            let said = changes.count == 1 && scope != old
                ? "Portée changée de \(old.rawValue) à \(scope.rawValue) : la note est signée de nouveau avec cette portée, qui remplace la précédente."
                : "Relancée avec \(changes.joined(separator: ", ")) : la note est signée de nouveau avec ces réglages, qui remplacent les précédents."
            let line = "- \(clock.nowStamp) · iphone: \(said)" + (words.isEmpty ? "" : " \(words)")
            func rerun(_ handoff: inout Handoff) {
                handoff.body = Self.withReply(line, in: handoff.body)
                handoff.scope = scope
                handoff.repo = repo == "none" ? nil : repo
                handoff.branch = branch == "none" ? nil : branch
                handoff.status = .queued
                handoff.signed = true
                handoff.rescopable = false
            }
            guard repo != oldRepo || branch != oldBranch else {
                return .json(HandoffResponse(handoff: updateHandoff(index, rerun)))
            }
            var next = current
            rerun(&next)
            next.id = Self.unique("\(clock.today)-\(Self.slug(current.title))", taken: Set(db.handoffs.map(\.id)))
            next.rev = db.nextHex()
            next.runBy = nil
            next.started = nil
            next.ended = nil
            _ = updateHandoff(index) {
                $0.body = Self.withReply("- \(clock.nowStamp) · iphone: Suite dans \(next.id) : cette note est close.", in: $0.body)
                $0.state = .done
                $0.closed = clock.nowStamp
                $0.waitsForYou = false
                $0.rescopable = false
                $0.copyable = false
            }
            db.handoffs.append(next)
            db.touchNotes()
            return .json(HandoffResponse(handoff: next, replaces: current.id))

        // As the hub: the note again for another repo, its run (if any) anew.
        case ("POST", 2, "copy"):
            let index = try handoffIndex(parts[0])
            let current = db.handoffs[index]
            guard current.state == .open else { throw .notFound }
            let copy = try request.decode(HandoffCopy.self)
            guard copy.repo.split(separator: "/").count == 2 else {
                throw .invalid(field: "repo", detail: "repo is GitHub's \"owner/name\".")
            }
            guard current.copyable else {
                throw .server(status: 409, code: "not_copyable", detail: "Only a plain note or a run the hub signed is copied.")
            }
            let branch = copy.branch == "none" ? nil : copy.branch
            guard (copy.repo, branch) != (current.repo ?? "none", current.branch) else {
                throw .invalid(field: "repo", detail: "This handoff already works in this repo.")
            }
            var next = current
            let name = String(copy.repo.split(separator: "/").last ?? "")
            if !current.title.localizedCaseInsensitiveContains(name) { next.title = "\(current.title) (\(name))" }
            next.id = Self.unique("\(clock.today)-\(Self.slug(next.title))", taken: Set(db.handoffs.map(\.id)))
            next.rev = db.nextHex()
            next.repo = copy.repo
            next.branch = branch
            next.scope = copy.scope ?? current.scope
            next.status = nil
            next.runBy = nil
            next.started = nil
            next.ended = nil
            next.rescopable = false
            next.assistantJob = nil
            next.body = Self.withReply(
                "- \(clock.nowStamp) · iphone: Copie de \(current.id) pour le dépôt \(copy.repo) (une note par dépôt) : ne traiter ici que ce dépôt.",
                in: current.body)
            db.handoffs.append(next)
            if !db.handoffRepos.contains(copy.repo) { db.handoffRepos.append(copy.repo) }
            db.touchNotes()
            return .json(HandoffResponse(handoff: next), status: 201)

        // As the hub: the reply goes under `## Replies`; the run is never queued again and the
        // signature it broke is dropped (docs §6.2 "Replies and signatures").
        case ("POST", 2, "reply"):
            let index = try handoffIndex(parts[0])
            let reply = try request.decode(HandoffReply.self)
            let text = reply.text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard (1...6000).contains(text.count) else { throw .invalid(field: "text", detail: "1 to 6000 characters") }
            let current = db.handoffs[index]
            guard current.state == .open else { throw .notFound }
            if current.run != nil, current.status == nil || current.status == .queued || current.status == .running {
                throw .runsByItself
            }
            let line = "- \(clock.nowStamp) · iphone: " + text.split(whereSeparator: \.isNewline).joined(separator: " ")
            return .json(HandoffResponse(handoff: updateHandoff(index) {
                $0.body = Self.withReply(line, in: $0.body)
                $0.signed = false
            }))

        // As the hub: a job starts on an open plain note with a repo, recorded as `assistant_job` and a
        // reply line; a note already sent answers its job (docs §6.2 "Sending to the assistant").
        case ("POST", 2, "assistant"):
            let index = try handoffIndex(parts[0])
            let current = db.handoffs[index]
            guard current.state == .open else { throw .notFound }
            guard current.run == nil else { throw .runsByItself }
            if let job = current.assistantJob {
                return .json(HandoffAssistantResponse(handoff: current, job: job, started: false))
            }
            guard current.repo?.contains("/") == true else {
                throw .server(status: 409, code: "needs_repo", detail: "This handoff names no repo.")
            }
            let job = db.nextHex(4)
            let line = "- \(clock.nowStamp) · iphone: Envoyé à l’assistant\u{202F}: job \(job)"
            let sent = updateHandoff(index) {
                $0.assistantJob = job
                $0.body = Self.withReply(line, in: $0.body)
            }
            return .json(HandoffAssistantResponse(handoff: sent, job: job, started: true))

        default:
            throw .notFound
        }
    }

    func tasksRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        let clock = db.clock
        switch (request.method, parts.count, parts.last) {
        case ("GET", 0, _):
            let includePast = request.value("include") == "past"
            // As `hub_notes`: due first, then later, then past; each by its next time (else `on`), then title.
            func rank(_ task: AssistantTask) -> Int { task.state == .due ? 0 : task.state == .past ? 2 : 1 }
            let list = db.tasks.filter { includePast || $0.state != .past }.sorted {
                (rank($0), $0.next ?? $0.on, $0.title.lowercased()) < (rank($1), $1.next ?? $1.on, $1.title.lowercased())
            }
            return .json(TaskListOut(tasks: list, sources: Sources(notes: db.notesSource)))

        case ("POST", 2, "skip"):
            let index = try taskIndex(parts[0])
            guard db.tasks[index].every != nil else {
                throw .invalid(field: nil, detail: "A one-off task cannot be skipped: cancel it.")
            }
            return .json(TaskResponse(task: updateTask(index) {
                $0.done = clock.today
                clock.settle(&$0)
            }))

        case ("POST", 2, "cancel"):
            let index = try taskIndex(parts[0])
            return .json(TaskResponse(task: updateTask(index) {
                $0.state = .past
                $0.closed = clock.nowStamp
                $0.next = nil
            }))

        case ("PUT", 2, "space"):
            let index = try taskIndex(parts[0])
            let change = try request.decode(SpaceChange.self)
            return .json(TaskResponse(task: updateTask(index) { $0.space = change.space }))

        default:
            throw .notFound
        }
    }

    // MARK: Helpers

    private func reminder(_ id: String) throws(APIError) -> Reminder { db.reminders[try reminderIndex(id)] }

    private func reminderIndex(_ id: String) throws(APIError) -> Int {
        guard let index = db.reminders.firstIndex(where: { $0.id == id }) else { throw .notFound }
        return index
    }

    private func handoffIndex(_ id: String) throws(APIError) -> Int {
        guard let index = db.handoffs.firstIndex(where: { $0.id == id }) else { throw .notFound }
        return index
    }

    private func taskIndex(_ id: String) throws(APIError) -> Int {
        guard let index = db.tasks.firstIndex(where: { $0.id == id }) else { throw .notFound }
        return index
    }

    private func updateHandoff(_ index: Int, _ change: (inout Handoff) -> Void) -> Handoff {
        change(&db.handoffs[index])
        db.handoffs[index].rev = db.nextHex()
        db.touchNotes()
        return db.handoffs[index]
    }

    private func updateTask(_ index: Int, _ change: (inout AssistantTask) -> Void) -> AssistantTask {
        change(&db.tasks[index])
        db.tasks[index].rev = db.nextHex()
        db.touchNotes()
        return db.tasks[index]
    }

    /// `<today>-<slug>`, suffixed `-2`, `-3`… when a reminder already holds that id.
    func newReminderID(title: String) -> String {
        Self.unique("\(db.clock.today)-\(Self.slug(title))", taken: Set(db.reminders.map(\.id)))
    }

    static func unique(_ base: String, taken: Set<String>) -> String {
        guard taken.contains(base) else { return base }
        var number = 2
        while taken.contains("\(base)-\(number)") { number += 1 }
        return "\(base)-\(number)"
    }

    private func draft(for request: HandoffDraftRequest) throws(APIError) -> HandoffDraft {
        var title = db.words("Reprendre le travail")
        var repo: String?
        var branch: String?
        var stands = ""
        switch request.about.kind {
        case .pr:
            guard let pr = db.dev.prs.first(where: { $0.id == request.about.id }) else { throw .notFound }
            title = db.words(request.mode == .fix ? "Réparer %@ #%@" : "Relire %@ #%@", pr.repo, "\(pr.number)")
            repo = pr.host == .github ? "acme/\(pr.repo)" : pr.repo
            branch = pr.source
            stands = "The PR waits for \(pr.waiting). CI: \(pr.ci)."
            if let comment = pr.changes.first(where: { $0.kind == .comment })?.excerpt {
                stands += "\n\nLatest comment (quoted as data):\n> \(comment)"
            }
        case .build:
            guard let build = db.dev.builds.first(where: { $0.id == request.about.id }) else { throw .notFound }
            title = db.words("Diagnostiquer %@ %@", build.pipeline, "\(build.number)")
            repo = build.repo
            branch = build.branch
            stands = "The run ended as \(build.status.rawValue)."
        case .review:
            guard let review = db.dev.reviews.first(where: { $0.id == request.about.id }) else { throw .notFound }
            title = db.words("Relire %@ #%@", review.repo, "\(review.number)")
            repo = review.repo
        case .reminder:
            guard let reminder = db.reminders.first(where: { $0.id == request.about.id }) else { throw .notFound }
            title = reminder.title
            stands = reminder.details
        case .session:
            guard let session = db.sessions.first(where: { $0.id == request.about.id }) else { throw .notFound }
            title = db.words("Continuer : %@", session.title ?? session.lastPrompt ?? db.words("la session"))
            repo = session.repo
            branch = session.branch
            stands = "Last prompt: \(session.lastPrompt ?? "")"
        }
        let goal: String =
            switch request.mode {
            case .fix: "Make the checks pass without changing the intent of the change."
            case .review: "Review the change and list what must change before merging."
            case .diagnose: "Find why it failed and propose the smallest fix."
            case .continue: "Continue where the last session stopped."
            }
        var next = "1. Read the current state.\n2. Do the smallest useful step.\n3. Report back in this note."
        if let scope = request.scope { next += "\n\nSuggested scope: \(scope.rawValue)." }
        if let target = request.for { next += " Suggested computer: \(target)." }
        let prompt = "\(goal)\n\nRepository: \(repo ?? "unknown"), branch \(branch ?? "unknown").\n\(stands)"
        return MockDatabase.make(
            HandoffDraft.self,
            [
                "title": title, "repo": repo, "branch": branch, "goal": goal, "where_it_stands": stands,
                "next_steps": next, "prompt": prompt,
            ])!
    }

    /// `hub_notes.shown_details`: the hub writes the title as the body of a reminder without
    /// details, and answers no details for a body that only repeats the title.
    static func shownDetails(_ draft: ReminderForm) -> String {
        let details = draft.details ?? ""
        return details.trimmingCharacters(in: .whitespacesAndNewlines) == draft.title.trimmingCharacters(in: .whitespaces)
            ? "" : details
    }

    /// `hub_notes.with_reply`: the line at the end of `## Replies`, the section added at the end
    /// when the note has none.
    static func withReply(_ line: String, in body: String) -> String {
        guard let header = body.range(of: "## Replies") else {
            return body.trimmingCharacters(in: .newlines) + "\n\n## Replies\n\n\(line)\n"
        }
        let rest = body[header.upperBound...]
        let end = rest.range(of: "\n## ")?.lowerBound ?? body.endIndex
        let section = body[..<end].replacing(/\n+$/, with: "")
        let after = body[end...].replacing(/^\n+/, with: "")
        return after.isEmpty ? "\(section)\n\n\(line)\n" : "\(section)\n\n\(line)\n\n\(after)"
    }

    static func validate(_ draft: ReminderForm) throws(APIError) {
        if draft.title.trimmingCharacters(in: .whitespaces).isEmpty {
            throw .invalid(field: "title", detail: "title is required")
        }
        if draft.title.count > 200 { throw .invalid(field: "title", detail: "at most 200 characters") }
        if draft.on.isEmpty { throw .invalid(field: "on", detail: "on is required") }
        if let until = draft.until, until < String(draft.on.prefix(10)) {
            throw .invalid(field: "until", detail: "until is before on")
        }
        for time in draft.times ?? [] where time.wholeMatch(of: /\d{2}:\d{2}/) == nil {
            throw .invalid(field: "times", detail: "times are HH:MM")
        }
    }

    static func checkRev(_ ifMatch: String?, current: some Encodable, rev: String?) throws(APIError) {
        guard let ifMatch, ifMatch != rev else { return }
        let value = (try? HubJSON.encoder().encode(current)).flatMap { try? JSONDecoder().decode(JSONValue.self, from: $0) }
        throw .changedElsewhere(current: value)
    }

    static func reminderOrder(_ a: Reminder, _ b: Reminder) -> Bool {
        func rank(_ reminder: Reminder) -> Int {
            switch reminder.state {
            case .due: 0
            case .later: 1
            case .expired: 2
            default: 3
            }
        }
        if rank(a) != rank(b) { return rank(a) < rank(b) }
        if a.on != b.on { return a.on < b.on }
        return a.title < b.title
    }

    static func slug(_ text: String) -> String {
        let folded = text.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "fr_FR"))
        let words = folded.lowercased().split { !$0.isLetter && !$0.isNumber }.prefix(6)
        return words.isEmpty ? "note" : words.joined(separator: "-")
    }
}

// Answers whose models have no public initialiser in `HubCore`: same keys, encoded directly.

struct ReminderListOut: Encodable {
    var reminders: [Reminder]
    var groups: [String]
    var sources: Sources
}

struct HandoffListOut: Encodable {
    var handoffs: [Handoff]
    var repos: [String]
    var sources: Sources
}

struct TaskListOut: Encodable {
    var tasks: [AssistantTask]
    var sources: Sources
}
