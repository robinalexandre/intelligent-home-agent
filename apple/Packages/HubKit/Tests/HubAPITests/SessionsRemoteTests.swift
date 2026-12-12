import Foundation
import HubCore
import Testing

@testable import HubAPI

@Suite("Talking to a session from the app")
struct SessionsRemoteTests {
    // MARK: Reading what the hub says

    @Test("The overview reads each computer, skips one it cannot read and fields it does not know")
    func overview() throws {
        let json = #"""
            {"machines": [
               {"machine": "mac", "enabled": true, "computer": "on", "runner": true, "online": true,
                "last_poll_at": "2026-12-12T09:00:00Z", "repos": [{"id": "widgets", "default": true}, {"id": "lineup"}, {"nope": 1}],
                "coder": false, "runner_version": "1.0", "ready": true, "activity": ["later"]},
               {"machine": "windows", "enabled": false, "computer": "sleeping", "runner": false, "online": false,
                "last_poll_at": null, "repos": [], "coder": false, "runner_version": null, "ready": false},
               {"enabled": true}],
             "queue_hours": {"default": 48, "max": 168}, "prompt_minutes": 30,
             "permission_modes": ["default", "acceptEdits", "plan", "auto"], "later": {"x": 1}}
            """#
        let overview = try HubJSON.decode(RemoteOverview.self, from: Data(json.utf8))
        #expect(overview.machines.map(\.machine) == ["mac", "windows"])
        let mac = try #require(overview.machine("mac"))
        #expect(mac.ready && mac.blocker == nil)
        #expect(mac.repos.map(\.id) == ["widgets", "lineup"])
        #expect(mac.defaultRepo?.id == "widgets")
        #expect(mac.lastPollAt == Instant.parse("2026-12-12T09:00:00Z"))
        let windows = try #require(overview.machine("windows"))
        #expect(windows.computer == .unknown)
        #expect(windows.blocker == .appSwitchOff)
        #expect(overview.ready.map(\.machine) == ["mac"])
        #expect(overview.permissionModes.last == "auto")
        #expect(overview.queueHours.max == 168 && overview.promptMinutes == 30)
    }

    @Test("What stands between a computer and a message, first missing first")
    func blockers() {
        #expect(RemoteMachine(machine: "a").blocker == .appSwitchOff)
        #expect(RemoteMachine(machine: "a", enabled: true).blocker == .noRunner)
        #expect(RemoteMachine(machine: "a", enabled: true, runner: true).blocker == .computerOff)
        #expect(RemoteMachine(machine: "a", enabled: true, computer: .off, runner: true).blocker == .computerOff)
        #expect(RemoteMachine(machine: "a", enabled: true, computer: .on, runner: true).blocker == .notReady)
        #expect(RemoteMachine(machine: "a", enabled: true, computer: .on, runner: true, ready: true).blocker == nil)
    }

    @Test("A command and its prompt read leniently: unknown states, a later decision, new fields")
    func command() throws {
        let json = #"""
            {"command": {"id": "rc_0123456789abcdef", "machine": "mac", "kind": "send",
              "session_id": "3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f", "repo": "widgets", "branch": null,
              "permission_mode": "default", "text": "Run the tests again", "state": "paused", "held": "asleep",
              "stop_requested": false, "created_at": "2026-12-12T09:00:00Z", "expires_at": "2026-12-14T09:00:00Z",
              "started_at": null, "finished_at": null, "detail": null, "risk": "high",
              "prompt": {"id": "rp_0123456789abcdef", "command_id": "rc_0123456789abcdef",
                "session_id": "3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f", "machine": "mac", "kind": "permission",
                "tool": "Bash", "summary": "Run the tests", "detail": "npm test", "questions": null,
                "state": "pending", "decision": "always", "message": null, "answers": null, "risk": true,
                "created_at": "2026-12-12T09:01:00Z", "expires_at": "2026-12-12T09:31:00Z", "answered_at": null}}}
            """#
        let command = try HubJSON.decode(RemoteCommandAnswer.self, from: Data(json.utf8)).command
        #expect(command.state == .unknown)
        #expect(!command.state.isActive)
        #expect(command.held == .unknown)
        #expect(command.text == "Run the tests again")
        let prompt = try #require(command.prompt)
        #expect(prompt.kind == .permission && prompt.state == .pending)
        #expect(prompt.decision == .unknown)
        #expect(prompt.detail == "npm test")
        #expect(!prompt.isQuestion)
    }

    @Test("A question reads its choices; answers are a label, several, or words")
    func question() throws {
        let json = #"""
            {"prompts": [
              {"id": "rp_1", "session_id": "s", "machine": "mac", "kind": "question", "state": "answered", "decision": "allow",
               "questions": [{"question": "Which format?", "header": "Format", "multi_select": false,
                              "options": [{"label": "CSV", "description": "Plain"}, {"label": "JSON"}]},
                             {"question": "Which columns?", "multi_select": true, "options": [{"label": "Date"}, {"label": "Amount"}]}],
               "answers": {"Which format?": "CSV", "Which columns?": ["Date", "Amount"]}},
              {"id": 3},
              {"id": "rp_2", "session_id": "s", "machine": "mac", "kind": "survey", "state": "later"}]}
            """#
        let prompts = try HubJSON.decode(RemotePromptsPage.self, from: Data(json.utf8)).prompts
        #expect(prompts.map(\.id) == ["rp_1", "rp_2"])
        let question = prompts[0]
        #expect(question.isQuestion)
        #expect(question.questions?.map(\.multiSelect) == [false, true])
        #expect(question.questions?.first?.options.first?.description == "Plain")
        #expect(question.answers?["Which format?"] == .one("CSV"))
        #expect(question.answers?["Which columns?"]?.labels == ["Date", "Amount"])
        #expect(prompts[1].kind == .unknown && prompts[1].state == .unknown)
    }

    @Test("The rights read each rule, hook and file with its source; none reported is null")
    func rights() throws {
        let json = #"""
            {"session_id": "s", "machine": "mac", "command_id": "rc_1", "reported_at": "2026-12-12T09:00:00Z",
             "rights": {"permission_mode": "default", "default_mode": {"value": "acceptEdits", "source": "project"},
               "permissions": [{"kind": "allow", "rule": "Bash(npm test:*)", "source": "project"},
                               {"kind": "ask", "rule": "Bash(git push:*)", "source": "local"},
                               {"kind": "deny", "rule": "Read(./.env)", "source": "project"},
                               {"kind": "maybe", "rule": "Edit", "source": "policy"}, {"kind": "allow"}],
               "hooks": [{"event": "PostToolUse", "matcher": "Edit", "type": "command", "command": "npx prettier", "source": "project"},
                         {"event": "PermissionRequest", "matcher": null, "type": "command", "command": "python3 hook", "source": "runner"}],
               "files": [{"source": "project", "path": ".claude/settings.json", "found": true},
                         {"source": "local", "path": ".claude/settings.local.json", "found": false}],
               "truncated": true}}
            """#
        let report = try HubJSON.decode(SessionRightsReport.self, from: Data(json.utf8))
        let rights = try #require(report.rights)
        #expect(rights.rules(.allow).map(\.rule) == ["Bash(npm test:*)"])
        #expect(rights.rules(.ask).first?.source == "local")
        #expect(rights.rules(.deny).count == 1)
        #expect(rights.rules(.unknown).first?.source == "policy")
        #expect(rights.hooks.map(\.event) == ["PostToolUse", "PermissionRequest"])
        #expect(rights.hooks[1].matcher == nil)
        #expect(rights.files.map(\.found) == [true, false])
        #expect(rights.defaultMode == RightsDefaultMode(value: "acceptEdits", source: "project"))
        #expect(rights.truncated)
        let none = try HubJSON.decode(
            SessionRightsReport.self,
            from: Data(#"{"session_id": "s", "machine": null, "command_id": null, "reported_at": null, "rights": null}"#.utf8))
        #expect(none.rights == nil && none.reportedAt == nil)
    }

    @Test("A branch is checked as the hub checks it")
    func branches() {
        for good in ["main", "feat/export/csv", "_x", "v1.2", "fix-1"] { #expect(RemoteStart.isPlainBranch(good), "\(good)") }
        for bad in ["", "-x", "/x", "x/", "a..b", "a//b", "a/.b", ".x", "x.lock", "a/b.lock/c", "é", "a b", "a~1", String(repeating: "a", count: 201)] {
            #expect(!RemoteStart.isPlainBranch(bad), "\(bad)")
        }
    }

    // MARK: Requests

    @Test("Each route says what the API says, sends no empty field, and a creating one carries its key")
    func routes() throws {
        #expect(Routes.SessionsRemote.overview().routeDescription == "GET /sessions/remote")
        let switched = Routes.SessionsRemote.setMachine("mac", enabled: true)
        #expect(switched.routeDescription == "PUT /sessions/remote/machines/mac")
        #expect(bodyObject(switched.body)["enabled"] as? Bool == true)

        let send = Routes.SessionsRemote.send(RemoteSend(sessionID: "s1", text: "Run\nthe tests"))
        #expect(send.routeDescription == "POST /sessions/remote/send")
        #expect(send.idempotencyKey != nil)
        let body = bodyObject(send.body)
        #expect(body["session_id"] as? String == "s1" && body["text"] as? String == "Run\nthe tests")
        #expect(body.keys.sorted() == ["session_id", "text"])

        let start = Routes.SessionsRemote.start(
            RemoteStart(machine: "mac", repo: "widgets", branch: "feat/x", text: "Go", permissionMode: "plan", expiresInHours: 4))
        #expect(start.idempotencyKey != nil)
        let started = bodyObject(start.body)
        #expect(started["permission_mode"] as? String == "plan" && started["expires_in_hours"] as? Int == 4)
        #expect(started["branch"] as? String == "feat/x")

        let commands = Routes.SessionsRemote.commands(sessionID: "s1", active: true, limit: 500)
        #expect(query(commands) == ["session_id": "s1", "active": "true", "limit": "200"])
        #expect(Routes.SessionsRemote.cancel("rc_1").routeDescription == "POST /sessions/remote/commands/rc_1/cancel")
        #expect(query(Routes.SessionsRemote.prompts(sessionID: "s1")) == ["state": "pending", "session_id": "s1"])
        #expect(query(Routes.SessionsRemote.prompts(state: nil)).isEmpty)

        let answer = Routes.SessionsRemote.answer(
            "rp_1", RemoteAnswer(decision: .allow, answers: ["Which?": .one("CSV"), "Columns?": .many(["Date", "Amount"])]))
        let answerBody = bodyObject(answer.body)
        #expect(answerBody["decision"] as? String == "allow")
        #expect((answerBody["answers"] as? [String: Any])?["Columns?"] as? [String] == ["Date", "Amount"])
        #expect(answerBody["message"] == nil)
        #expect(Routes.Sessions.rights("s1").routeDescription == "GET /sessions/s1/rights")
    }

    @Test("A refusal to drive a session is read from its code; another code is not one")
    func refusals() {
        func error(_ status: Int, _ code: String) -> APIError {
            APIError.from(status: status, body: Data(#"{"code": "\#(code)", "detail": "x"}"#.utf8), retryAfter: nil)
        }
        #expect(error(403, "untrusted_pairing").sessionRemoteRefusal == .untrustedPairing)
        #expect(error(403, "no_passkey").sessionRemoteRefusal?.isTrust == true)
        #expect(error(403, "passkey_required").sessionRemoteRefusal == .passkeyRequired)
        #expect(error(409, "computer_off").sessionRemoteRefusal == .computerOff)
        #expect(error(409, "no_repo").sessionRemoteRefusal == .noRepo)
        #expect(error(409, "finished").sessionRemoteRefusal == .finished)
        #expect(error(409, "not_latest").sessionRemoteRefusal == nil)
        #expect(error(404, "not_found").sessionRemoteRefusal == nil)
    }

    @Test("The feature is named sessions_remote and found missing by its overview's path")
    func feature() {
        #expect(HubFeature(rawValue: "sessions_remote") == .sessionsRemote)
        #expect(HubFeature(rootPath: "/sessions/remote") == .sessionsRemote)
    }

    // MARK: The mock hub

    private static let open = "3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f"
    private static let windows = "b7c8d9e0-f1a2-4b3c-8d4e-5f6a7b8c9d0e"

    private func quickMock() async -> MockHubClient {
        let mock = fixedMock()
        await mock.server.edit { $0.sessionsRemote.step = 0 }
        return mock
    }

    @Test("Mock: a message runs, asks a permission, and its reply lands in the transcript once allowed")
    func mockSend() async throws {
        let mock = await quickMock()
        let overview = try await mock.send(Routes.SessionsRemote.overview())
        #expect(overview.machine("mac")?.ready == true)
        #expect(overview.machine("windows")?.ready == false)

        let before = try await mock.send(Routes.Sessions.messages(Self.open, limit: 500)).total
        let queued = try await mock.send(Routes.SessionsRemote.send(RemoteSend(sessionID: Self.open, text: "Run the tests again"))).command
        #expect(queued.state == .queued && queued.machine == "mac")

        var prompt: RemotePrompt?
        for _ in 0..<4 where prompt == nil {
            prompt = try await mock.send(Routes.SessionsRemote.prompts(sessionID: Self.open)).prompts.first
        }
        let asked = try #require(prompt)
        #expect(asked.kind == .permission && asked.commandID == queued.id)
        let running = try await mock.send(Routes.SessionsRemote.command(queued.id)).command
        #expect(running.state == .running && running.prompt?.id == asked.id)

        let answered = try await mock.send(Routes.SessionsRemote.answer(asked.id, RemoteAnswer(decision: .allow))).prompt
        #expect(answered.state == .answered && answered.decision == .allow)
        await #expect(throws: APIError.server(status: 409, code: "answered", detail: "This prompt is no longer pending.")) {
            _ = try await mock.send(Routes.SessionsRemote.answer(asked.id, RemoteAnswer(decision: .deny)))
        }
        let done = try await mock.send(Routes.SessionsRemote.command(queued.id)).command
        #expect(done.state == .done && done.text == nil)
        let after = try await mock.send(Routes.Sessions.messages(Self.open, limit: 500))
        #expect(after.total == before + 2)
        #expect(after.messages.suffix(2).first?.text == "Run the tests again")
        let rights = try await mock.send(Routes.Sessions.rights(Self.open))
        #expect(rights.commandID == queued.id && rights.rights?.permissions.isEmpty == false)
    }

    @Test("Mock: a new session is listed open at once and asks its questions; a wrong answer is refused")
    func mockStart() async throws {
        let mock = await quickMock()
        await #expect(throws: APIError.invalid(field: "repo", detail: "repo is one of the folders the computer offers.")) {
            _ = try await mock.send(Routes.SessionsRemote.start(RemoteStart(machine: "mac", repo: "elsewhere", text: "Go")))
        }
        await #expect(throws: APIError.invalid(field: "branch", detail: "branch is a plain branch name (letters, digits, . _ / -).")) {
            _ = try await mock.send(Routes.SessionsRemote.start(RemoteStart(machine: "mac", branch: "-x", text: "Go")))
        }
        let command = try await mock.send(
            Routes.SessionsRemote.start(RemoteStart(machine: "mac", branch: "feat/export/csv", text: "Add a CSV export\nwith tests"))
        ).command
        #expect(command.startsSession && command.repo == "widgets")
        let listed = try await mock.send(Routes.Sessions.list()).sessions.first { $0.id == command.sessionID }
        #expect(listed?.open == true && listed?.title == "Add a CSV export" && listed?.branch == "feat/export/csv")

        var prompt: RemotePrompt?
        for _ in 0..<4 where prompt == nil {
            prompt = try await mock.send(Routes.SessionsRemote.prompts(sessionID: command.sessionID)).prompts.first
        }
        let question = try #require(prompt)
        #expect(question.isQuestion)
        let questions = try #require(question.questions)
        await #expect(throws: APIError.invalid(field: "answers", detail: "answers holds one answer per question.")) {
            _ = try await mock.send(
                Routes.SessionsRemote.answer(question.id, RemoteAnswer(decision: .allow, answers: [questions[0].question: .one("CSV")])))
        }
        var answers: [String: RemoteAnswerValue] = [questions[0].question: .one("CSV")]
        answers[questions[1].question] = .many(questions[1].options.prefix(2).map(\.label))
        let answered = try await mock.send(Routes.SessionsRemote.answer(question.id, RemoteAnswer(decision: .allow, answers: answers))).prompt
        #expect(answered.answers == answers)
    }

    @Test("Mock: a queued message can be canceled once; a computer that is not ready refuses with its reason")
    func mockRefusals() async throws {
        let mock = fixedMock()
        await mock.server.edit { $0.sessionsRemote.step = 3600 }
        let queued = try await mock.send(Routes.SessionsRemote.send(RemoteSend(sessionID: Self.open, text: "Hello"))).command
        let canceled = try await mock.send(Routes.SessionsRemote.cancel(queued.id)).command
        #expect(canceled.state == .canceled && canceled.text == nil)
        let error = await #expect(throws: APIError.self) { _ = try await mock.send(Routes.SessionsRemote.cancel(queued.id)) }
        #expect(error?.sessionRemoteRefusal == .finished)

        let off = await #expect(throws: APIError.self) {
            _ = try await mock.send(Routes.SessionsRemote.send(RemoteSend(sessionID: Self.windows, text: "Hello")))
        }
        #expect(off?.sessionRemoteRefusal == .remoteOff)
        let windows = try await mock.send(Routes.SessionsRemote.setMachine("windows", enabled: true)).machine
        #expect(windows.enabled && windows.blocker == .noRunner)
        let noRunner = await #expect(throws: APIError.self) {
            _ = try await mock.send(Routes.SessionsRemote.send(RemoteSend(sessionID: Self.windows, text: "Hello")))
        }
        #expect(noRunner?.sessionRemoteRefusal == .noRunner)
        await #expect(throws: APIError.notFound) {
            _ = try await mock.send(Routes.Sessions.rights("00000000-0000-4000-8000-000000000000"))
        }
        let unreported = try await mock.send(Routes.Sessions.rights(Self.windows))
        #expect(unreported.rights == nil)
    }

    @Test("Mock: turning a computer off cancels what waits for it")
    func mockTurnOff() async throws {
        let mock = fixedMock()
        await mock.server.edit { $0.sessionsRemote.step = 3600 }
        let queued = try await mock.send(Routes.SessionsRemote.send(RemoteSend(sessionID: Self.open, text: "Hello"))).command
        _ = try await mock.send(Routes.SessionsRemote.setMachine("mac", enabled: false))
        let after = try await mock.send(Routes.SessionsRemote.commands(sessionID: Self.open)).commands
        #expect(after.first { $0.id == queued.id }?.state == .canceled)
        let active = try await mock.send(Routes.SessionsRemote.commands(active: true)).commands
        #expect(active.isEmpty)
    }
}
