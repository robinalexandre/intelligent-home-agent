import Foundation
import HubCore
import HubFixtures
import Testing
@testable import HubAPI

@Suite("Chat")
struct ChatTests {
    // MARK: Routes

    @Test("Routes: paths, the page query, the stream's descriptor")
    func routes() {
        #expect(Routes.Chat.overview().path == "/chat")
        #expect(query(Routes.Chat.messages(before: 40, limit: 500)) == ["before": "40", "limit": "100"])
        #expect(query(Routes.Chat.messages(after: 12)) == ["after": "12", "limit": "50"])
        let send = Routes.Chat.send(ChatMessageIn(text: "Salut"))
        #expect(send.method == .post && send.idempotencyKey != nil)
        #expect(Routes.Chat.cancel(turn: "t_1").path == "/chat/turns/t_1/cancel")
        #expect(query(Routes.Chat.proposals(thread: "all")) == ["thread": "all"])
        #expect(Routes.Chat.approve(ChatProposalSelection(thread: "lineup", items: [])).idempotencyKey != nil)
        let events = Routes.Chat.events(after: 42)
        #expect(events.path == "/chat/events" && events.accept == "text/event-stream")
        #expect(events.query == [QueryItem("after", "42")])
    }

    @Test("An upload travels as base64 and a text without files sends no files key")
    func uploads() throws {
        let body = ChatMessageIn(text: "", files: [ChatUpload(name: "a.m4a", mimetype: "audio/mp4", data: Data([1, 2, 3]))])
        let json = bodyObject(try HubJSON.encode(body))
        let files = try #require(json["files"] as? [[String: Any]])
        #expect(files.first?["data"] as? String == "AQID")
        #expect(bodyObject(try HubJSON.encode(ChatMessageIn(text: "x", files: [])))["files"] == nil)
    }

    @Test("A reply names the message it answers as reply_to, and a plain message sends no such key")
    func replyTo() throws {
        let reply = bodyObject(try HubJSON.encode(ChatMessageIn(text: "et le second ?", replyTo: "m_2")))
        #expect(reply["reply_to"] as? String == "m_2")
        #expect(bodyObject(try HubJSON.encode(ChatMessageIn(text: "x")))["reply_to"] == nil)
    }

    // MARK: The event stream

    @Test("Server-sent events: names, data over lines, ids, comments and CRLF")
    func serverSentEvents() {
        var parser = ServerSentEventParser()
        let lines = [
            ": keep-alive", "", "id: 42", "event: message", "data: {\"a\":", "data: 1}", "",
            "event: state\r", "data: {}\r", "\r", "data: plain", "",
        ]
        let events = lines.compactMap { parser.feed($0) }
        #expect(events.count == 3)
        #expect(events[0] == .init(name: "message", data: "{\"a\":\n1}", id: "42"))
        #expect(events[1].name == "state" && events[1].id == nil)
        #expect(events[2].name == "message" && events[2].data == "plain")
        #expect(parser.lastEventID == "42")
    }

    @Test("Chat events decode by name; an unknown one is skipped")
    func chatEvents() throws {
        let state = Data(#"{"working": true, "turn": "t_1", "since": "2026-12-07T09:12:03Z", "progress": "Reading"}"#.utf8)
        #expect(ChatEvent(name: "state", data: state) == .state(ChatState(working: true, turn: "t_1", since: Instant.parse("2026-12-07T09:12:03Z"), progress: "Reading")))
        let page = try Fixtures.decode(ChatMessagesPage.self, from: "chat-messages")
        let message = try HubJSON.encode(page.messages[0])
        #expect(ChatEvent(name: "message", data: message) == .message(page.messages[0]))
        #expect(ChatEvent(name: "message_changed", data: message) == .messageChanged(page.messages[0]))
        let proposals = try Fixtures.data("chat-proposals")
        guard case .proposals(let thread, let list)? = ChatEvent(name: "proposals", data: proposals) else {
            Issue.record("proposals did not decode")
            return
        }
        #expect(thread == "lineup" && list.count == 3)
        #expect(ChatEvent(name: "typing", data: Data("{}".utf8)) == nil)
    }

    @Test("A warning level this build does not know warns at the strongest")
    func readLevels() throws {
        let unknown = Data(#"{"number": 1, "rev": "r", "summary": "s", "read": "aimed", "status": "pending", "note": null}"#.utf8)
        #expect(try HubJSON.decode(ChatItem.self, from: unknown).read == .hostile)
        let missing = Data(#"{"number": 1, "rev": "r", "summary": "s", "status": "pending", "note": null}"#.utf8)
        #expect(try HubJSON.decode(ChatItem.self, from: missing).read == .others)
    }

    @Test("Pictures get a cache name from their hash; other files do not")
    func imageNames() {
        let sha = String(repeating: "a", count: 64)
        #expect(ChatFile(name: "a.png", mimetype: "image/png", size: 1, sha256: sha).imageCacheName == "\(sha).png")
        #expect(ChatFile(name: "a.pdf", mimetype: "application/pdf", size: 1, sha256: sha).imageCacheName == nil)
        #expect(ChatFile(name: "a.jpg", mimetype: "image/jpeg", size: 1, sha256: "../x").imageCacheName == nil)
    }

    // MARK: The client's stream

    @Test("The stream hands every line, blank ones included, with the token and Last-Event-ID")
    func clientStream() async throws {
        let transport = StreamingStub(status: 200, body: "id: 1\nevent: message\ndata: {}\n\n: ping\n")
        let client = HubClient(
            configuration: HubClient.Configuration(host: "hub.example.test")!, transport: transport, token: { "hub_test" })
        let lines = try await client.lines(Routes.Chat.events(after: 3), lastEventID: "7")
        var seen: [String] = []
        for try await line in lines { seen.append(line) }
        #expect(seen == ["id: 1", "event: message", "data: {}", "", ": ping"])
        let request = try #require(await transport.last)
        #expect(request.value(forHTTPHeaderField: "Authorization") == "Bearer hub_test")
        #expect(request.value(forHTTPHeaderField: "Last-Event-ID") == "7")
        #expect(request.value(forHTTPHeaderField: "Accept") == "text/event-stream")
        #expect(request.url?.query == "after=3")
    }

    @Test("A refused stream throws the hub's error; a client that cannot stream says so")
    func clientStreamErrors() async throws {
        let transport = StreamingStub(status: 429, body: #"{"code": "rate_limited", "detail": "3 streams"}"#)
        let client = HubClient(
            configuration: HubClient.Configuration(host: "hub.example.test")!, transport: transport, token: { "hub_test" })
        await #expect(throws: APIError.rateLimited(retryAfter: nil)) {
            _ = try await client.lines(Routes.Chat.events(after: nil), lastEventID: nil)
        }
        await #expect(throws: APIError.streamUnsupported) {
            _ = try await fixedMock().lines(Routes.Chat.events(after: nil), lastEventID: nil)
        }
    }

    // MARK: The mock

    @Test("A message is kept, its turn runs, the reply comes after it")
    func sendAndAnswer() async throws {
        let mock = fixedMock()
        await mock.server.setChatAnswerDelay(0)
        let before = try await mock.send(Routes.Chat.messages())
        let last = try #require(before.messages.last?.seq)
        let sent = try await mock.send(Routes.Chat.send(ChatMessageIn(text: "Bonjour")))
        #expect(sent.message.seq == last + 1 && sent.turn.status == .queued)
        let turn = try await mock.send(Routes.Chat.turn(sent.turn.id)).turn
        #expect(turn.status == .done && turn.reply != nil)
        let after = try await mock.send(Routes.Chat.messages(after: sent.message.seq))
        #expect(after.messages.map(\.kind) == [.progress, .text])
        #expect(after.messages.last?.id == turn.reply)
    }

    @Test("A voice message goes alone; it is transcribed and answered aloud")
    func voice() async throws {
        let mock = fixedMock()
        await mock.server.setChatAnswerDelay(0)
        let note = ChatUpload(name: "note.m4a", mimetype: "audio/mp4", data: Data(repeating: 1, count: 64))
        await #expect(throws: APIError.invalid(field: "files", detail: "A voice message goes alone, with no text.")) {
            _ = try await mock.send(Routes.Chat.send(ChatMessageIn(text: "et ça", files: [note])))
        }
        let sent = try await mock.send(Routes.Chat.send(ChatMessageIn(text: "", files: [note])))
        #expect(sent.message.kind == .voice && sent.message.transcript == nil)
        _ = try await mock.send(Routes.Chat.turn(sent.turn.id))
        let after = try await mock.send(Routes.Chat.messages(after: sent.message.seq - 1)).messages
        #expect(after.first?.transcript != nil)
        let reply = try #require(after.last)
        #expect(reply.kind == .voice && reply.audio?.isAudio == true && reply.transcript != nil)
        let audio = try await mock.send(Routes.Chat.file(try #require(reply.audio).sha256))
        #expect(!audio.isEmpty)
    }

    @Test("Approving names number and rev: a stale rev runs nothing, a good one runs only those")
    func approve() async throws {
        let mock = fixedMock()
        let all = try await mock.send(Routes.Chat.proposals()).proposals
        let waiting = all.filter { !$0.sendsEmail }
        #expect(waiting.count == 3 && all.count == 4)
        var stale = ChatProposalSelection(waiting)
        stale.items[0].rev = "000000000000"
        await #expect(throws: APIError.server(status: 409, code: "proposal_changed", detail: "These actions changed: choose again.")) {
            _ = try await mock.send(Routes.Chat.approve(stale))
        }
        #expect(try await mock.send(Routes.Chat.proposals()).proposals.count == 4)

        let outcome = try await mock.send(Routes.Chat.approve(ChatProposalSelection(Array(waiting.prefix(2))))).outcome
        #expect(outcome.done.map(\.number) == [1, 2] && outcome.message?.kind == .result)
        let declined = try await mock.send(Routes.Chat.decline(ChatProposalSelection([waiting[2]]))).outcome
        #expect(declined.declined == [3])
        #expect(try await mock.send(Routes.Chat.proposals()).proposals.map(\.number) == [4])
        let card = try #require(try await mock.send(Routes.Chat.messages()).messages.first { $0.kind == .proposals })
        #expect(card.items.map(\.status) == [.done, .done, .declined] && card.mark == .done)
        await #expect(throws: APIError.server(status: 409, code: "proposal_changed", detail: "These actions changed: choose again.")) {
            _ = try await mock.send(Routes.Chat.approve(ChatProposalSelection([waiting[0]])))
        }
    }

    @Test("Another thread's actions are approved from the app, with no message in lineup")
    func otherThread() async throws {
        let mock = fixedMock()
        let overview = try await mock.send(Routes.Chat.overview())
        #expect(overview.othersWaiting.map(\.id) == ["whatsapp"])
        let waiting = try await mock.send(Routes.Chat.proposals(thread: "whatsapp")).proposals
        let outcome = try await mock.send(Routes.Chat.approve(ChatProposalSelection(waiting))).outcome
        #expect(outcome.thread == "whatsapp" && outcome.message == nil && outcome.done.count == 1)
    }

    @Test("A choice is answered once, among its options")
    func choice() async throws {
        let mock = fixedMock()
        await #expect(throws: APIError.invalid(field: "selected", detail: "Pick among the options.")) {
            _ = try await mock.send(Routes.Chat.choose("c_6b2e0f9a41d7", selected: ["Dimanche"]))
        }
        let answer = try await mock.send(Routes.Chat.choose("c_6b2e0f9a41d7", selected: ["Vendredi"]))
        #expect(answer.turn != nil)
        await #expect(throws: APIError.server(status: 409, code: "answered", detail: "This question is answered.")) {
            _ = try await mock.send(Routes.Chat.choose("c_6b2e0f9a41d7", selected: ["Lundi"]))
        }
    }

    @Test("Cancel stops a turn and says so")
    func cancel() async throws {
        let mock = fixedMock()
        await mock.server.setChatAnswerDelay(60)
        let sent = try await mock.send(Routes.Chat.send(ChatMessageIn(text: "Long travail")))
        let cancelled = try await mock.send(Routes.Chat.cancel(turn: sent.turn.id)).turn
        #expect(cancelled.status == .cancelled)
        #expect(try await mock.send(Routes.Chat.messages()).messages.last?.kind == .notice)
        #expect(try await mock.send(Routes.Chat.overview()).thread.working == false)
    }
}

/// A transport that streams a fixed body, or answers an error.
actor StreamingStub: HubStreamingTransport {
    let status: Int
    let body: String
    private(set) var last: URLRequest?

    init(status: Int, body: String) {
        self.status = status
        self.body = body
    }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        last = request
        return (Data(body.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
    }

    func open(_ request: URLRequest) async throws -> (HTTPURLResponse, lines: AsyncThrowingStream<String, any Error>?, errorBody: Data) {
        last = request
        let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!
        guard (200..<300).contains(status) else { return (response, nil, Data(body.utf8)) }
        let bytes = AsyncStream<UInt8> { continuation in
            for byte in Data(body.utf8) { continuation.yield(byte) }
            continuation.finish()
        }
        return (response, LineSplitter.lines(of: bytes), Data())
    }
}
