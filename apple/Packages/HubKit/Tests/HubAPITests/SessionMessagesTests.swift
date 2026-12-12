import Foundation
import HubCore
import Testing

@testable import HubAPI

@Suite("Sending a pull request's news to its session")
struct SessionMessagesTests {
    private func json(_ data: Data?) -> [String: Any] {
        guard let data else { return [:] }
        return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
    }

    @Test("The draft is a read: what it is about, the topic, and the check or comment it names")
    func draftRoute() throws {
        let request = SessionMessageDraftRequest.failedCheck("build", pr: "widgets-412-ab12cd34")
        let endpoint = Routes.SessionMessages.draft(request)
        #expect(endpoint.routeDescription == "POST /sessions/remote/draft")
        #expect(endpoint.idempotencyKey == nil)
        let body = json(endpoint.body)
        #expect(body["topic"] as? String == "ci")
        #expect(body["check"] as? String == "build")
        #expect((body["about"] as? [String: String]) == ["kind": "pr", "id": "widgets-412-ab12cd34"])
        #expect(body["comment"] == nil)
        let comment = json(Routes.SessionMessages.draft(.comment(Change(kind: .comment, text: "new comment by Jo: why?"), pr: "p")).body)
        #expect(comment["topic"] as? String == "comment" && comment["comment"] as? String == "new comment by Jo: why?")
        let run = json(Routes.SessionMessages.draft(.failedRun("b_91c2e07a")).body)
        #expect((run["about"] as? [String: String])?["kind"] == "build" && run["topic"] as? String == "ci")
    }

    @Test("A hunk names its file, index and head; the question goes only when there is one, line breaks kept")
    func hunkRequest() throws {
        let hunk = SessionMessageDraftRequest.Hunk(path: "src/app.py", index: 1, head: "0123abcd")
        let explain = json(Routes.SessionMessages.draft(.hunk(hunk, pr: "p")).body)
        #expect(explain as NSDictionary == [
            "about": ["kind": "pr", "id": "p"], "topic": "hunk",
            "hunk": ["path": "src/app.py", "index": 1, "head": "0123abcd"],
        ])
        #expect(json(Routes.SessionMessages.draft(.hunk(hunk, pr: "p", question: "  \n ")).body)["question"] == nil)
        let asked = json(Routes.SessionMessages.draft(.hunk(hunk, pr: "p", question: " Why x?\nAnd y? \n")).body)
        #expect(asked["question"] as? String == "Why x?\nAnd y?")
        let long = SessionMessageDraftRequest.hunk(hunk, pr: "p", question: String(repeating: "é", count: 2_500))
        #expect(long.question?.unicodeScalars.count == SessionMessageLimits.question)

        // The other topics are encoded as before: no hunk, no question.
        let conflict = try HubJSON.encode(SessionMessageDraftRequest.conflict(pr: "p"))
        #expect(String(decoding: conflict, as: UTF8.self) == #"{"about":{"id":"p","kind":"pr"},"topic":"conflict"}"#)
    }

    @Test("A hunk's draft asks for plan mode, and send and start carry it; the others carry none")
    func permissionMode() throws {
        let body = #"{"topic": "hunk", "text": "Explain this hunk.", "start": {"machine": "mac"}, "permission_mode": "plan"}"#
        let draft = try HubJSON.decode(SessionMessageDraft.self, from: Data(body.utf8))
        #expect(draft.topic == .hunk && draft.permissionMode == "plan" && draft.isReadOnly)
        #expect(try HubJSON.decode(SessionMessageDraft.self, from: Data(#"{"text": "t"}"#.utf8)).permissionMode == nil)

        let send = Routes.SessionMessages.send(SessionMessageSend(sessionID: "3f2a", text: "Q", permissionMode: "plan"), idempotencyKey: "k")
        #expect(json(send.body) as NSDictionary == ["session_id": "3f2a", "text": "Q", "permission_mode": "plan"])
        let start = Routes.SessionMessages.start(
            SessionMessageStart(machine: "mac", repo: nil, branch: "feat/x", text: "Q", permissionMode: "plan"), idempotencyKey: "k")
        #expect(json(start.body) as NSDictionary == ["machine": "mac", "branch": "feat/x", "text": "Q", "permission_mode": "plan"])
    }

    @Test("Send and start carry the sheet's one key, so a second tap queues nothing more")
    func sendAndStart() {
        let send = Routes.SessionMessages.send(SessionMessageSend(sessionID: "3f2a", text: "Fix it"), idempotencyKey: "k-1")
        #expect(send.routeDescription == "POST /sessions/remote/send")
        #expect(send.idempotencyKey == "k-1")
        #expect(json(send.body) as NSDictionary == ["session_id": "3f2a", "text": "Fix it"])
        let start = Routes.SessionMessages.start(
            SessionMessageStart(machine: "mac", repo: "widgets", branch: "feat/x", text: "Fix it"), idempotencyKey: "k-1")
        #expect(start.routeDescription == "POST /sessions/remote/start")
        #expect(start.idempotencyKey == "k-1")
        #expect(json(start.body) as NSDictionary == ["machine": "mac", "repo": "widgets", "branch": "feat/x", "text": "Fix it"])
    }

    @Test("A draft names the session, or where one can start, or why none can take it")
    func draftAnswer() throws {
        let withSession = #"""
            {"about": {"kind": "pr", "id": "p"}, "topic": "ci", "text": "CI failed.\n\nlog", "repo": "widgets", "branch": "feat/x",
             "session": {"id": "3f2a0000-0000-4000-8000-000000000000", "space": "perso", "kind": "interactive", "machine": "mac",
                         "repo": "widgets", "worktree": null, "branch": "feat/x", "title": "Fix the importer", "last_prompt": null,
                         "entrypoint": "cli", "version": "2.1.0", "started_at": "2026-12-12T09:00:00Z", "last_at": "2026-12-12T10:00:00Z",
                         "messages": 4, "prompts": 1, "prs": [], "open": false, "state": null, "agents": 0},
             "start": null, "reason": null, "can_send": true, "refusal": null, "later": {"x": 1}}
            """#
        let draft = try HubJSON.decode(SessionMessageDraft.self, from: Data(withSession.utf8))
        #expect(draft.text == "CI failed.\n\nlog" && draft.topic == .ci && draft.canSend)
        guard case .session(let session) = draft.target else {
            Issue.record("the PR's session is the target")
            return
        }
        #expect(session.machine == "mac" && session.title == "Fix the importer")

        let start = #"{"text": "t", "start": {"machine": "mac", "repo": "widgets", "branch": "feat/x"}, "can_send": false, "refusal": "untrusted_pairing"}"#
        let starting = try HubJSON.decode(SessionMessageDraft.self, from: Data(start.utf8))
        #expect(starting.target == .start(.init(machine: "mac", repo: "widgets", branch: "feat/x")))
        #expect(!starting.canSend && starting.refusal == "untrusted_pairing")

        let none = #"{"text": "t", "session": {"id": 3}, "reason": "a_newer_reason", "topic": "later"}"#
        let nothing = try HubJSON.decode(SessionMessageDraft.self, from: Data(none.utf8))
        #expect(nothing.session == nil && nothing.topic == nil && nothing.canSend)
        #expect(nothing.target == .nowhere(.other))
        #expect(try HubJSON.decode(SessionMessageDraft.self, from: Data(#"{"text": "t"}"#.utf8)).target == .nowhere(.noComputer))
    }

    @Test("The queued command is read leniently")
    func queued() throws {
        let body = #"{"command": {"id": "rc_0123456789abcdef", "machine": "mac", "kind": "send", "session_id": "3f2a", "state": "queued", "held": 3}}"#
        let queued = try HubJSON.decode(SessionMessageQueued.self, from: Data(body.utf8))
        #expect(queued.command.id == "rc_0123456789abcdef" && queued.command.state == "queued")
    }

    @Test("A PR's push suggests its red CI, then its conflict, then its latest human comment")
    func suggestions() {
        let comment = Change(kind: .comment, text: "new comment by Jo on a.py: why?", author: "Jo")
        let bot = Change(kind: .comment, text: "new comment by ci (bot): done", author: "ci", bot: true)
        let red = PullRequest(
            id: "p", repo: "widgets", number: 1, title: "t", conflicts: true,
            checks: [Check(name: "lint", state: .passed), Check(name: "build", state: .failed)], changes: [comment, bot])
        #expect(SessionMessageDraftRequest.suggested(for: red) == .failedCheck("build", pr: "p"))
        #expect(SessionMessageDraftRequest.suggested(for: red, commentFirst: true) == .comment(comment, pr: "p"))
        let conflicting = PullRequest(id: "p", repo: "widgets", number: 1, title: "t", conflicts: true)
        #expect(SessionMessageDraftRequest.suggested(for: conflicting) == .conflict(pr: "p"))
        let quiet = PullRequest(id: "p", repo: "widgets", number: 1, title: "t", changes: [bot])
        #expect(SessionMessageDraftRequest.suggested(for: quiet) == nil)
        let merged = PullRequest(id: "p", repo: "widgets", number: 1, title: "t", status: .merged, conflicts: true)
        #expect(SessionMessageDraftRequest.suggested(for: merged) == nil)
        #expect(SessionMessageDraftRequest.suggested(for: Build(id: "b", repo: "w", pipeline: "ci", number: "1", status: .failed)) == .failedRun("b"))
        #expect(SessionMessageDraftRequest.suggested(for: Build(id: "b", repo: "w", pipeline: "ci", number: "1", status: .succeeded)) == nil)
    }

    @Test("Only a hub that lists dev_to_session, with dev and sessions, offers it; an older one shows nothing")
    func gating() {
        #expect(HubAbout(features: ["dev", "sessions", "sessions_remote", "dev_to_session"]).sendsDevToSessions)
        #expect(!HubAbout(features: ["dev", "sessions", "sessions_remote"]).sendsDevToSessions)
        #expect(!HubAbout(features: ["sessions", "dev_to_session"]).sendsDevToSessions)
        #expect(!HubAbout().sendsDevToSessions)
        #expect(HubFeature(rawValue: "dev_to_session") == .devToSession)
    }
}
