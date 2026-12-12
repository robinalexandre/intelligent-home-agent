import Foundation
import HubCore

// Talking to a session from the app (`docs/hub-api.md` §8.4): the computers' switches, the
// queue, the prompts and the rights. The demo's computer "mac" is ready; a message runs a
// moment later, asks one prompt (a permission, a question for a new session, a plan in plan
// mode), and once answered its reply lands in the transcript.

struct MockSessionsRemote: Sendable {
    struct Machine: Sendable {
        var name: String
        var enabled: Bool
        var computer: ComputerSwitch?
        var runner: Bool
        var repos: [RemoteRepo]
        var coder = false

        var ready: Bool { enabled && runner && computer == .on }
    }

    /// What the demo's runner does with a command, in wall time: the fixed clock of tests and
    /// screenshots never moves, the run still goes on.
    struct Run: Sendable {
        var queuedAt: Date
        var startedAt: Date?
        var promptID: String?
        var answeredAt: Date?
    }

    var machines: [Machine] = []
    var commands: [RemoteCommand] = []
    var runs: [String: Run] = [:]
    var prompts: [RemotePrompt] = []
    var rights: [String: SessionRightsReport] = [:]
    /// Messages each run added to its session's transcript: role, kind, text.
    var replies: [String: [(role: String, kind: String, text: String)]] = [:]
    /// Seconds between the steps of a run.
    var step: TimeInterval = 1.5

    static func demo(machines names: [String]) -> MockSessionsRemote {
        var remote = MockSessionsRemote()
        let known = names.isEmpty ? ["mac"] : names
        remote.machines = known.map { name in
            name == "mac"
                ? Machine(
                    name: name, enabled: true, computer: .on, runner: true,
                    repos: [RemoteRepo(id: "widgets", isDefault: true), RemoteRepo(id: "lineup")])
                : Machine(name: name, enabled: false, computer: nil, runner: false, repos: [])
        }
        return remote
    }

    static func demoRights(permissionMode: String = "default") -> SessionRights {
        SessionRights(
            permissionMode: permissionMode,
            defaultMode: RightsDefaultMode(value: "acceptEdits", source: "project"),
            permissions: [
                RightsRule(kind: .allow, rule: "Bash(npm test:*)", source: "project"),
                RightsRule(kind: .allow, rule: "Read(./**)", source: "project"),
                RightsRule(kind: .ask, rule: "Bash(git push:*)", source: "project"),
                RightsRule(kind: .deny, rule: "Read(./.env)", source: "project"),
                RightsRule(kind: .allow, rule: "Bash(npm run lint)", source: "local"),
            ],
            hooks: [
                RightsHook(event: "PostToolUse", matcher: "Edit|Write", command: "npx prettier --write \"$FILE\"", source: "project"),
                RightsHook(event: "PermissionRequest", matcher: nil, command: "python3 -I session_remote.py hook", source: "runner"),
            ],
            files: [
                RightsFile(source: "project", path: ".claude/settings.json", found: true),
                RightsFile(source: "local", path: ".claude/settings.local.json", found: true),
                RightsFile(source: "runner", path: "this run's settings", found: true),
            ])
    }
}

extension MockServer {
    func sessionsRemoteRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        let id = parts.count > 1 ? parts[1] : ""
        switch (request.method, Self.shape(parts, words: ["machines", "send", "start", "commands", "cancel", "prompts", "answer"])) {
        case ("GET", ""):
            return .json(remoteOverview())

        case ("PUT", "machines/*"):
            struct Body: Decodable { var enabled: Bool? }
            guard let enabled = try request.decode(Body.self).enabled else {
                throw .invalid(field: "enabled", detail: "enabled is true or false.")
            }
            if let index = db.sessionsRemote.machines.firstIndex(where: { $0.name == id }) {
                db.sessionsRemote.machines[index].enabled = enabled
            } else {
                guard db.sessions.contains(where: { $0.machine == id }) else { throw .notFound }
                db.sessionsRemote.machines.append(.init(name: id, enabled: enabled, computer: nil, runner: false, repos: []))
            }
            if !enabled { stopAll(on: id) }
            return .json(RemoteMachineAnswer(machine: remoteMachine(id)))

        case ("POST", "send"):
            let body = try request.decode(RemoteSend.self)
            let text = try remoteText(body.text)
            guard let session = db.sessions.first(where: { $0.id == body.sessionID }) else { throw .notFound }
            try checkReady(session.machine)
            let command = newCommand(
                machine: session.machine, kind: "send", sessionID: session.id, repo: session.repo, branch: session.branch,
                text: text, mode: body.permissionMode, hours: body.expiresInHours)
            return .json(RemoteCommandAnswer(command: command), status: 201)

        case ("POST", "start"):
            let body = try request.decode(RemoteStart.self)
            let text = try remoteText(body.text)
            try checkReady(body.machine)
            let machine = db.sessionsRemote.machines.first { $0.name == body.machine }
            guard let repos = machine?.repos, !repos.isEmpty else {
                throw .server(status: 409, code: "no_repo", detail: "This computer allows no folder.")
            }
            let repo = body.repo ?? (repos.first(where: \.isDefault) ?? repos[0]).id
            guard repos.contains(where: { $0.id == repo }) else {
                throw .invalid(field: "repo", detail: "repo is one of the folders the computer offers.")
            }
            if let branch = body.branch, !RemoteStart.isPlainBranch(branch) {
                throw .invalid(field: "branch", detail: "branch is a plain branch name (letters, digits, . _ / -).")
            }
            let sessionID = newSessionID()
            let firstLine = text.split(separator: "\n", omittingEmptySubsequences: true).first.map(String.init) ?? text
            db.sessions.insert(
                SessionSummary(
                    id: sessionID, space: db.sessions.first?.space ?? .pro, kind: .interactive, machine: body.machine,
                    repo: repo, branch: body.branch, title: String(firstLine.prefix(120)), lastPrompt: String(text.prefix(140)),
                    entrypoint: "sdk-cli", startedAt: db.clock.now, lastAt: db.clock.now, messages: 0, prompts: 0, open: true),
                at: 0)
            let command = newCommand(
                machine: body.machine, kind: "start", sessionID: sessionID, repo: repo, branch: body.branch, text: text,
                mode: body.permissionMode, hours: body.expiresInHours)
            return .json(RemoteCommandAnswer(command: command), status: 201)

        case ("GET", "commands"):
            let active = request.value("active") == "true"
            let limit = min(max(Int(request.value("limit") ?? "") ?? 50, 1), 200)
            let found = db.sessionsRemote.commands
                .filter { command in
                    (request.value("session_id").map { $0 == command.sessionID } ?? true)
                        && (request.value("machine").map { $0 == command.machine } ?? true)
                        && (!active || command.state.isActive)
                }
                .reversed()
                .prefix(limit)
                .map(withPrompt)
            return .json(RemoteCommandsPage(commands: Array(found)))

        case ("GET", "commands/*"):
            guard let command = db.sessionsRemote.commands.first(where: { $0.id == id }) else { throw .notFound }
            return .json(RemoteCommandAnswer(command: withPrompt(command)))

        case ("POST", "commands/*/cancel"):
            guard let index = db.sessionsRemote.commands.firstIndex(where: { $0.id == id }) else { throw .notFound }
            switch db.sessionsRemote.commands[index].state {
            case .queued: finish(index, as: .canceled)
            case .running: db.sessionsRemote.commands[index].stopRequested = true
            default: throw .server(status: 409, code: "finished", detail: "This message already ended.")
            }
            return .json(RemoteCommandAnswer(command: withPrompt(db.sessionsRemote.commands[index])))

        case ("GET", "prompts"):
            if let state = request.value("state"), RemotePromptState(rawValue: state) == nil {
                throw .badRequest(detail: "unknown state")
            }
            let found = db.sessionsRemote.prompts
                .filter { prompt in
                    (request.value("state").map { $0 == prompt.state.rawValue } ?? true)
                        && (request.value("session_id").map { $0 == prompt.sessionID } ?? true)
                }
                .reversed()
                .prefix(200)
            return .json(RemotePromptsPage(prompts: Array(found)))

        case ("POST", "prompts/*/answer"):
            guard let index = db.sessionsRemote.prompts.firstIndex(where: { $0.id == id }) else { throw .notFound }
            let answer = try request.decode(RemoteAnswer.self)
            guard let decision = RemoteDecision(rawValue: answer.decision), decision != .unknown else {
                throw .invalid(field: "decision", detail: "decision is allow or deny.")
            }
            var prompt = db.sessionsRemote.prompts[index]
            guard prompt.state == .pending else {
                throw .server(status: 409, code: prompt.state.rawValue, detail: "This prompt is no longer pending.")
            }
            if decision == .allow, prompt.kind == .question {
                let asked = Set((prompt.questions ?? []).map(\.question))
                guard let answers = answer.answers, Set(answers.keys) == asked,
                    answers.values.allSatisfy({ !$0.labels.isEmpty && $0.labels.allSatisfy { !$0.trimmingCharacters(in: .whitespaces).isEmpty } })
                else { throw .invalid(field: "answers", detail: "answers holds one answer per question.") }
                prompt.answers = answers
            }
            prompt.state = .answered
            prompt.decision = decision
            prompt.message = decision == .deny ? answer.message : nil
            prompt.answeredAt = db.clock.now
            db.sessionsRemote.prompts[index] = prompt
            if let command = prompt.commandID { db.sessionsRemote.runs[command]?.answeredAt = Date() }
            return .json(RemotePromptAnswer(prompt: prompt))

        default:
            throw .notFound
        }
    }

    func sessionRightsRoute(_ id: String) throws(APIError) -> MockResponse {
        guard db.sessions.contains(where: { $0.id == id }) else { throw .notFound }
        return .json(db.sessionsRemote.rights[id] ?? SessionRightsReport(sessionID: id))
    }

    // MARK: Helpers

    private func remoteOverview() -> RemoteOverview {
        let names = Set(db.sessionsRemote.machines.map(\.name)).union(db.sessions.map(\.machine))
        return RemoteOverview(machines: names.sorted().map(remoteMachine))
    }

    private func remoteMachine(_ name: String) -> RemoteMachine {
        guard let machine = db.sessionsRemote.machines.first(where: { $0.name == name }) else {
            return RemoteMachine(machine: name)
        }
        return RemoteMachine(
            machine: name, enabled: machine.enabled, computer: machine.computer, runner: machine.runner,
            online: machine.runner && machine.computer == .on, lastPollAt: machine.runner ? db.clock.now : nil,
            repos: machine.repos, coder: machine.coder, runnerVersion: machine.runner ? "1.0" : nil, ready: machine.ready)
    }

    private func checkReady(_ name: String) throws(APIError) {
        guard let machine = db.sessionsRemote.machines.first(where: { $0.name == name }), machine.enabled else {
            throw .server(status: 409, code: "remote_off", detail: "Turn this computer on in the app first.")
        }
        guard machine.runner else {
            throw .server(status: 409, code: "no_runner", detail: "No runner is paired for this computer.")
        }
        guard machine.computer == .on else {
            throw .server(status: 409, code: "computer_off", detail: "This computer has not turned it on.")
        }
    }

    private func remoteText(_ text: String) throws(APIError) -> String {
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, text.count <= 20_000 else {
            throw .invalid(field: "text", detail: "text is 1 to 20000 characters.")
        }
        return text
    }

    private func newSessionID() -> String {
        let hex = Array(db.nextHex(32))
        func part(_ range: Range<Int>) -> String { String(hex[range]) }
        return [part(0..<8), part(8..<12), "4" + part(13..<16), "8" + part(17..<20), part(20..<32)].joined(separator: "-")
    }

    private func newCommand(
        machine: String, kind: String, sessionID: String, repo: String?, branch: String?, text: String, mode: String?,
        hours: Int?
    ) -> RemoteCommand {
        let now = db.clock.now
        let command = RemoteCommand(
            id: "rc_" + db.nextHex(16), machine: machine, kind: kind, sessionID: sessionID, repo: repo, branch: branch,
            permissionMode: mode ?? "default", text: text, state: .queued, createdAt: now,
            expiresAt: now.addingTimeInterval(Double(min(max(hours ?? 48, 1), 168)) * 3600))
        db.sessionsRemote.commands.append(command)
        db.sessionsRemote.runs[command.id] = MockSessionsRemote.Run(queuedAt: Date())
        return command
    }

    private func withPrompt(_ command: RemoteCommand) -> RemoteCommand {
        var copy = command
        copy.prompt = db.sessionsRemote.prompts.first { $0.commandID == command.id && $0.state == .pending }
        return copy
    }

    private func finish(_ index: Int, as state: RemoteCommandState) {
        db.finishRemote(index, as: state)
    }

    private func stopAll(on machine: String) {
        for index in db.sessionsRemote.commands.indices where db.sessionsRemote.commands[index].machine == machine {
            switch db.sessionsRemote.commands[index].state {
            case .queued: finish(index, as: .canceled)
            case .running: db.sessionsRemote.commands[index].stopRequested = true
            default: break
            }
        }
    }
}

extension MockDatabase {
    /// The demo's runner, one step per read of the hub: queued, running, a prompt, its answer, done.
    mutating func advanceRemote(now wall: Date = Date()) {
        let step = sessionsRemote.step
        for index in sessionsRemote.commands.indices {
            let command = sessionsRemote.commands[index]
            guard command.state.isActive, var run = sessionsRemote.runs[command.id] else { continue }
            if command.state == .queued, let expires = command.expiresAt, clock.now >= expires {
                finishRemote(index, as: .expired)
                continue
            }
            if command.stopRequested {
                finishRemote(index, as: .canceled)
                continue
            }
            switch command.state {
            case .queued where wall >= run.queuedAt.addingTimeInterval(step):
                run.startedAt = wall
                sessionsRemote.commands[index].state = .running
                sessionsRemote.commands[index].startedAt = clock.now
                sessionsRemote.rights[command.sessionID] = SessionRightsReport(
                    sessionID: command.sessionID, machine: command.machine, commandID: command.id, reportedAt: clock.now,
                    rights: MockSessionsRemote.demoRights(permissionMode: command.permissionMode ?? "default"))
            case .running:
                guard let started = run.startedAt else { break }
                if run.promptID == nil, wall >= started.addingTimeInterval(step) {
                    run.promptID = askPrompt(for: command)
                } else if let promptID = run.promptID,
                    let prompt = sessionsRemote.prompts.first(where: { $0.id == promptID }), prompt.state != .pending,
                    wall >= (run.answeredAt ?? started).addingTimeInterval(step)
                {
                    reply(to: command, after: prompt)
                    finishRemote(index, as: .done)
                }
            default:
                break
            }
            sessionsRemote.runs[command.id] = run
        }
        for index in sessionsRemote.prompts.indices where sessionsRemote.prompts[index].state == .pending {
            if let expires = sessionsRemote.prompts[index].expiresAt, clock.now >= expires {
                sessionsRemote.prompts[index].state = .expired
                if let command = sessionsRemote.prompts[index].commandID { sessionsRemote.runs[command]?.answeredAt = wall }
            }
        }
    }

    mutating func finishRemote(_ index: Int, as state: RemoteCommandState) {
        sessionsRemote.commands[index].state = state
        sessionsRemote.commands[index].text = nil
        sessionsRemote.commands[index].finishedAt = clock.now
        sessionsRemote.commands[index].stopRequested = false
        let id = sessionsRemote.commands[index].id
        for prompt in sessionsRemote.prompts.indices where sessionsRemote.prompts[prompt].commandID == id
            && sessionsRemote.prompts[prompt].state == .pending
        {
            sessionsRemote.prompts[prompt].state = .canceled
        }
        if state == .expired, sessionsRemote.commands[index].startsSession {
            let session = sessionsRemote.commands[index].sessionID
            sessions.removeAll { $0.id == session }
        }
    }

    private mutating func askPrompt(for command: RemoteCommand) -> String {
        let id = "rp_" + nextHex(16)
        let now = clock.now
        let prompt: RemotePrompt
        if command.permissionMode == "plan" {
            prompt = RemotePrompt(
                id: id, commandID: command.id, sessionID: command.sessionID, machine: command.machine, kind: .plan,
                tool: "ExitPlanMode", summary: words("Plan : exporter les commandes en CSV"),
                detail: words("1. Ajouter une route d’export\n2. Écrire le CSV en flux\n3. Ajouter un test"),
                createdAt: now, expiresAt: now.addingTimeInterval(30 * 60))
        } else if command.startsSession {
            prompt = RemotePrompt(
                id: id, commandID: command.id, sessionID: command.sessionID, machine: command.machine, kind: .question,
                tool: "AskUserQuestion",
                questions: [
                    RemoteQuestion(
                        question: words("Quel format pour l’export ?"), header: words("Format"), multiSelect: false,
                        options: [
                            RemoteQuestionOption(label: "CSV", description: words("Simple, lu par un tableur")),
                            RemoteQuestionOption(label: "JSON", description: words("Pour une autre app")),
                        ]),
                    RemoteQuestion(
                        question: words("Quelles colonnes garder ?"), header: words("Colonnes"), multiSelect: true,
                        options: [
                            RemoteQuestionOption(label: words("Date")), RemoteQuestionOption(label: words("Montant")),
                            RemoteQuestionOption(label: words("Client")),
                        ]),
                ],
                createdAt: now, expiresAt: now.addingTimeInterval(30 * 60))
        } else {
            prompt = RemotePrompt(
                id: id, commandID: command.id, sessionID: command.sessionID, machine: command.machine, kind: .permission,
                tool: "Bash", summary: words("Lancer les tests"), detail: "npm test", createdAt: now,
                expiresAt: now.addingTimeInterval(30 * 60))
        }
        sessionsRemote.prompts.append(prompt)
        return id
    }

    private mutating func reply(to command: RemoteCommand, after prompt: RemotePrompt) {
        var lines = sessionsRemote.replies[command.sessionID] ?? []
        if let text = sessionsRemote.commands.first(where: { $0.id == command.id })?.text {
            lines.append(("user", "prompt", text))
        }
        let answer: String =
            switch (prompt.state, prompt.decision) {
            case (.answered, .allow): words("C’est fait : les tests passent.")
            case (.answered, .deny): words("D’accord, je n’ai rien lancé.")
            default: words("Pas de réponse : je n’ai rien lancé.")
            }
        lines.append(("assistant", "text", answer))
        sessionsRemote.replies[command.sessionID] = lines
        if let index = sessions.firstIndex(where: { $0.id == command.sessionID }) {
            sessions[index].lastAt = clock.now
            sessions[index].open = true
        }
    }
}
