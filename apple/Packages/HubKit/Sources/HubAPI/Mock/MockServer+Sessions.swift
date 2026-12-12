import Foundation
import HubCore

// Sessions: list, detail, transcript pages and search (`docs/hub-api.md` §8.3).

extension MockServer {
    func sessionsRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        if parts.first == "remote" { return try sessionsRemoteRoute(request, parts: Array(parts.dropFirst())) }
        guard request.method == "GET" else { throw .forbidden }
        let id = parts.first ?? ""
        if parts.count == 2, parts[1] == "rights" { return try sessionRightsRoute(id) }
        switch Self.shape(parts, words: ["facets", "search", "messages"]) {
        case "":
            let filtered = try filterSessions(request)
            let limit = min(max(Int(request.value("limit") ?? "") ?? 50, 1), 200)
            let offset = Int(request.value("cursor") ?? "") ?? 0
            let page = Array(filtered.dropFirst(offset).prefix(limit))
            let next = offset + limit < filtered.count ? String(offset + limit) : nil
            return .json(SessionListOut(sessions: page, nextCursor: next, sources: Sources(sessions: sessionsFreshness())))

        case "facets":
            return .json(db.facets)

        case "search":
            return .json(try search(request))

        case "*":
            guard let session = db.sessions.first(where: { $0.id == id }) else { throw .notFound }
            if let detail = db.sessionDetail, detail.session.id == id {
                var copy = detail
                copy.session = session
                return .json(copy)
            }
            let outline = [SessionDetailOut.Entry(index: 0, ts: session.startedAt, text: session.title ?? "")]
            return .json(SessionDetailOut(session: session, outline: outline, agents: []))

        case "*/messages":
            guard let session = db.sessions.first(where: { $0.id == id }) else { throw .notFound }
            let all = messages(for: session, stream: request.value("stream") ?? "main")
            let limit = min(max(Int(request.value("limit") ?? "") ?? 100, 1), 500)
            let slice: ArraySlice<Message>
            if let after = request.value("after").flatMap(Int.init) {
                slice = all.filter { $0.index > after }.prefix(limit)
            } else if let before = request.value("before").flatMap(Int.init) {
                slice = all.filter { $0.index < before }.suffix(limit)
            } else if let around = request.value("around").flatMap(Int.init) {
                let position = all.firstIndex { $0.index >= around } ?? 0
                let start = max(0, position - limit / 2)
                slice = all[start..<min(all.count, start + limit)]
            } else {
                slice = all.prefix(limit)
            }
            return .json(
                MessagesPageOut(
                    messages: Array(slice), firstIndex: slice.first?.index, lastIndex: slice.last?.index,
                    total: all.count))

        default:
            throw .notFound
        }
    }

    func sessionsFreshness() -> SessionUploads? {
        MockDatabase.make(
            SessionUploads.self,
            [
                "machines": Dictionary(grouping: db.sessions, by: \.machine).keys.sorted().map { machine in
                    [
                        "machine": machine,
                        "last_upload_at": db.sessions.filter { $0.machine == machine }.compactMap(\.lastAt).max()
                            .map(Instant.format) as Any,
                    ]
                }
            ])
    }

    private func filterSessions(_ request: MockRequest) throws(APIError) -> [SessionSummary] {
        let kind = request.value("kind") ?? "interactive"
        guard ["interactive", "automation", "all"].contains(kind) else { throw .badRequest(detail: "unknown kind") }
        return db.sessions.filter { session in
            (kind == "all" || session.kind.rawValue == kind)
                && (request.value("repo").map { $0 == session.repo } ?? true)
                && (request.value("machine").map { $0 == session.machine } ?? true)
                && (request.value("branch").map { $0 == session.branch } ?? true)
                && (request.value("from").map { db.clock.day(of: session.lastAt ?? .distantPast) >= $0 } ?? true)
                && (request.value("to").map { db.clock.day(of: session.startedAt ?? .distantPast) <= $0 } ?? true)
        }
        .sorted { ($0.lastAt ?? .distantPast) > ($1.lastAt ?? .distantPast) }
    }

    private func messages(for session: SessionSummary, stream: String) -> [Message] {
        let replies = stream == "main" ? db.sessionsRemote.replies[session.id] ?? [] : []
        if stream == "main", let page = db.sessionMessages, db.sessionDetail?.session.id == session.id {
            return page.messages + remoteMessages(replies, after: page.messages.last)
        }
        // A session started from the app has only what its runs said.
        let started = db.sessionsRemote.commands.contains { $0.sessionID == session.id && $0.startsSession }
        let lines: [(String, String, String)] =
            started
            ? []
            : [
                ("user", "prompt", session.lastPrompt ?? session.title ?? ""),
                ("assistant", "text", "I'll start by reading the code involved."),
                ("assistant", "text", "Done. The change is small and the tests pass."),
            ]
        return (lines + replies.map { ($0.role, $0.kind, $0.text) }).enumerated().compactMap { index, line in
            MockDatabase.make(
                Message.self,
                [
                    "index": index, "ts": Instant.format((session.startedAt ?? db.clock.now).addingTimeInterval(Double(index) * 90)),
                    "role": line.0, "kind": line.1, "text": line.2, "origin": line.0 == "user" ? "human" : nil,
                    "images": 0,
                ])
        }
    }

    /// What the app's runs added after the fixture's own transcript.
    private func remoteMessages(_ replies: [(role: String, kind: String, text: String)], after last: Message?) -> [Message] {
        let start = (last?.index ?? -1) + 1
        let at = last?.ts ?? db.clock.now
        return replies.enumerated().compactMap { offset, line in
            MockDatabase.make(
                Message.self,
                [
                    "index": start + offset, "ts": Instant.format(at.addingTimeInterval(Double(offset + 1) * 30)),
                    "role": line.role, "kind": line.kind, "text": line.text, "origin": line.role == "user" ? "human" : nil,
                    "images": 0,
                ])
        }
    }

    private func search(_ request: MockRequest) throws(APIError) -> SessionSearchOut {
        guard let q = request.value("q")?.trimmingCharacters(in: .whitespaces), (1...200).contains(q.count) else {
            throw .invalid(field: "q", detail: "q is 1 to 200 characters")
        }
        guard q.contains(where: { $0.isLetter || $0.isNumber }) else {
            throw .invalid(field: "q", detail: "q needs at least one letter or digit.")
        }
        let scope = request.value("in") ?? "all"
        let words = q.split(separator: " ").map { Self.fold(String($0)) }
        var results: [SessionSearchOut.Result] = []
        var totalMessages = 0
        for session in try filterSessionsForSearch(request) {
            var hits: [SessionSearchOut.Hit] = []
            let titleMatches = scope != "messages" && Self.mark(session.title ?? "", words: words) != nil
            if scope != "titles" {
                let agents = db.sessionDetail?.session.id == session.id ? db.sessionDetail?.agents.map(\.stream) ?? [] : []
                for stream in ["main"] + agents {
                    for message in messages(for: session, stream: stream) {
                        guard let text = message.text, let snippet = Self.mark(text, words: words) else { continue }
                        hits.append(
                            .init(index: message.index, stream: stream, role: message.role.rawValue, ts: message.ts, snippet: snippet))
                    }
                }
            }
            // A title match lists the session with no hit of its own: the row already shows the title.
            guard titleMatches || !hits.isEmpty else { continue }
            totalMessages += hits.count
            results.append(.init(session: session, hits: Array(hits.prefix(3))))
        }
        let limit = min(max(Int(request.value("limit") ?? "") ?? 20, 1), 200)
        return SessionSearchOut(
            q: q, totalMessages: totalMessages, totalSessions: results.count, results: Array(results.prefix(limit)),
            nextCursor: nil)
    }

    private func filterSessionsForSearch(_ request: MockRequest) throws(APIError) -> [SessionSummary] {
        var copy = request
        if copy.value("kind") == nil { copy.query["kind"] = ["all"] }
        return try filterSessions(copy)
    }

    static func fold(_ text: String) -> String {
        text.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "fr_FR"))
    }

    /// The text with every word of the query that starts a word wrapped in « and », or `nil` when none does.
    static func mark(_ text: String, words: [String]) -> String? {
        let folded = fold(text)
        var ranges: [Range<String.Index>] = []
        for word in words where !word.isEmpty {
            var searchStart = folded.startIndex
            while let range = folded.range(of: word, range: searchStart..<folded.endIndex) {
                let atWordStart = range.lowerBound == folded.startIndex
                    || !folded[folded.index(before: range.lowerBound)].isLetter
                if atWordStart {
                    var end = range.upperBound
                    while end < folded.endIndex, folded[end].isLetter { end = folded.index(after: end) }
                    ranges.append(range.lowerBound..<end)
                }
                searchStart = range.upperBound
            }
        }
        guard !ranges.isEmpty, folded.count == text.count else { return ranges.isEmpty ? nil : text }
        var result = ""
        var cursor = text.startIndex
        for range in ranges.sorted(by: { $0.lowerBound < $1.lowerBound }) {
            let lower = text.index(text.startIndex, offsetBy: folded.distance(from: folded.startIndex, to: range.lowerBound))
            let upper = text.index(text.startIndex, offsetBy: folded.distance(from: folded.startIndex, to: range.upperBound))
            guard lower >= cursor else { continue }
            result += text[cursor..<lower] + "«" + text[lower..<upper] + "»"
            cursor = upper
        }
        return result + text[cursor...]
    }
}

struct SessionListOut: Encodable {
    var sessions: [SessionSummary]
    var nextCursor: String?
    var sources: Sources
}

struct SessionDetailOut: Encodable {
    struct Entry: Encodable {
        var index: Int
        var ts: Date?
        var text: String
    }

    var session: SessionSummary
    var outline: [Entry]
    var agents: [SessionAgent]
}

struct MessagesPageOut: Encodable {
    var messages: [Message]
    var firstIndex: Int?
    var lastIndex: Int?
    var total: Int
}

struct SessionSearchOut: Encodable {
    struct Hit: Encodable {
        var index: Int
        var stream: String
        var role: String
        var ts: Date?
        var snippet: String
    }

    struct Result: Encodable {
        var session: SessionSummary
        var hits: [Hit]
    }

    var q: String
    var totalMessages: Int
    var totalSessions: Int
    var results: [Result]
    var nextCursor: String?
}
