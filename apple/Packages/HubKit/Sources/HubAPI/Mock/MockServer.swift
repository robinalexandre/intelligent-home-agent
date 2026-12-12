import CryptoKit
import Foundation
import HubCore

/// An in-memory hub speaking HTTP to `HubClient`: the fixtures, the routes of `docs/hub-api.md`,
/// ETags, `If-Match`, idempotency keys and the error envelope.
public actor MockServer: HubTransport {
    public static let host = "mock.lineup.invalid"
    public static let token = "hub_" + String(repeating: "m", count: 43)

    public struct RecordedRequest: Sendable, Hashable {
        public var method: String
        public var path: String
        public var query: [String: String]
        public var headers: [String: String]
        /// Nil when there was none, or when it was over `recordedBodyLimit` (a meal photo).
        public var body: Data?
        public var bodySize: Int
    }

    /// `recorded` keeps the last requests only, and drops large bodies, so a long session stays small.
    public static let recordedLimit = 200
    public static let recordedBodyLimit = 64 * 1024

    var options: MockOptions
    var db: MockDatabase
    var offline: Bool
    var unpaired: Bool
    var failures: [MockFailure] = []
    var idempotent: [String: MockResponse] = [:]
    public private(set) var recorded: [RecordedRequest] = []

    public init(options: MockOptions = .preview) {
        self.options = options
        self.offline = options.scenario == .offline
        self.unpaired = options.scenario == .unpaired
        self.db = MockDatabase(
            clock: MockClock(options.clock), empty: options.scenario == .empty, words: MockWords(language: options.language))
        if !options.plansWorkout { db.workoutSlots = [] }
        failures = options.failures
        if options.scenario == .failing {
            failures.append(MockFailure("GET *"))
        }
    }

    func setOffline(_ value: Bool) { offline = value }
    func setLatency(_ value: Duration) { options.latency = value }
    func fail(_ pattern: String, with error: APIError) { failures.append(MockFailure(pattern, error)) }
    func clearFailures() { failures.removeAll() }
    /// Tests only: a state the fixtures do not hold (a run that just succeeded).
    func edit(_ change: @Sendable (inout MockDatabase) -> Void) { change(&db) }

    public func send(_ urlRequest: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let request = MockRequest(urlRequest)
        let size = request.body?.count ?? 0
        // A login typed from the phone's passwords is never kept, not even by the demo.
        let keepsBody = size <= Self.recordedBodyLimit && request.path != "/browser/fill"
        recorded.append(
            RecordedRequest(
                method: request.method, path: request.path, query: request.query.mapValues { $0.last ?? "" },
                headers: urlRequest.allHTTPHeaderFields ?? [:],
                body: keepsBody ? request.body : nil, bodySize: size))
        if recorded.count > Self.recordedLimit { recorded.removeFirst(recorded.count - Self.recordedLimit) }
        if options.latency > .zero { try await Task.sleep(for: options.latency) }
        if offline { throw URLError(.notConnectedToInternet) }

        let response = respond(to: request, headers: urlRequest.allHTTPHeaderFields ?? [:])
        var headers = ["Content-Type": response.contentType]
        headers.merge(response.headers) { $1 }
        if let etag = response.etag { headers["ETag"] = etag }
        let http = HTTPURLResponse(url: urlRequest.url!, statusCode: response.status, httpVersion: "HTTP/1.1", headerFields: headers)!
        return (response.body, http)
    }

    /// What `GET /about` answers in mock mode: every feature (none listed to hide), at the API
    /// level of the connectors signed in from the app and the computers asked (docs/compat.md).
    public static let about = HubAbout(assistantName: HubAbout.defaultAssistantName, languages: ["fr", "en"], apiLevel: 7)

    private func respond(to request: MockRequest, headers: [String: String]) -> MockResponse {
        if request.method == "GET", request.path == "/about" { return .json(Self.about) }
        if request.path != "/devices/pair" {
            if unpaired || headers["Authorization"] != "Bearer \(Self.token)" { return .error(.unauthorized) }
        }
        let routeKey = "\(request.method) \(request.path)"
        if let failure = failures.last(where: { Self.matches(routeKey, pattern: $0.pattern) }) {
            return .error(injected(failure.error, for: request))
        }
        if let key = headers["Idempotency-Key"], let replay = idempotent[key] { return replay }

        db.tick()
        var response: MockResponse
        do throws(APIError) {
            response = try route(request, ifMatch: headers["If-Match"].map(Self.unquote))
        } catch {
            return .error(error)
        }

        if request.method == "GET", response.status == 200, response.contentType.hasPrefix("application/json") {
            let tag = "W/\"\(Self.digest(Self.withoutGeneratedAt(response.body)))\""
            response.etag = tag
            if headers["If-None-Match"] == tag { return MockResponse(status: 304, body: Data(), etag: tag) }
        }
        if let key = headers["Idempotency-Key"], (200..<300).contains(response.status) {
            idempotent[key] = response
        }
        return response
    }

    /// `read_json`'s limit: every JSON body but a meal's (which carries its photo).
    static let bodyLimit = 32 * 1024

    private func route(_ request: MockRequest, ifMatch: String?) throws(APIError) -> MockResponse {
        let parts = request.segments
        if parts.first != "meals", parts.first != "chat", (request.body?.count ?? 0) > Self.bodyLimit { throw .tooLarge }
        switch parts.first {
        case "overview": return try overviewRoute(request)
        case "reminders": return try remindersRoute(request, parts: Array(parts.dropFirst()), ifMatch: ifMatch)
        case "handoffs": return try handoffsRoute(request, parts: Array(parts.dropFirst()), ifMatch: ifMatch)
        case "tasks": return try tasksRoute(request, parts: Array(parts.dropFirst()))
        case "repos":
            guard request.method == "GET", parts.count == 1 else { throw .notFound }
            return .json(ReposResponse(repos: db.handoffRepos))
        case "dev": return try devRoute(request, parts: Array(parts.dropFirst()))
        case "sessions": return try sessionsRoute(request, parts: Array(parts.dropFirst()))
        case "guides", "logs", "exercises": return try guidesRoute(request, parts: parts, ifMatch: ifMatch)
        case "workouts": return try workoutScheduleRoute(request, parts: parts)
        case "assistant": return try assistantRoute(request, parts: Array(parts.dropFirst()))
        case "meals": return try mealsRoute(request, parts: Array(parts.dropFirst()))
        case "images", "meal-photos": return try imagesRoute(request, parts: parts)
        case "kb": return try knowledgeRoute(request, parts: Array(parts.dropFirst()))
        case "devices", "pairing-codes": return try devicesRoute(request, parts: parts)
        case "settings", "refresh", "notifications": return try miscRoute(request, parts: parts)
        case "features" where parts.count >= 3 && parts[1] == "connectors" && parts[2] == "sign-in":
            return try connectorSignInRoute(request, parts: parts)
        case "features": return try featuresRoute(request, parts: parts)
        case "handoff-trust": return try handoffTrustRoute(request, parts: parts)
        case "browser": return try browserRoute(request, parts: parts)
        case "to-connect": return try toConnectRoute(request, parts: parts)
        case "restart":
            guard request.method == "POST", parts.count == 1 else { throw .notFound }
            return .json(RestartAnswer(), status: 202)
        case "server": return try serverPartsRoute(request, parts: parts)
        case "main-channels": return try mainChannelsRoute(request, parts: parts)
        case "updates": return try updatesRoute(request, parts: parts)
        case "location": return try locationRoute(request, parts: parts, ifMatch: ifMatch)
        case "followups": return try followUpsRoute(request, parts: parts)
        case "sentinel": return try sentinelRoute(request, parts: parts)
        case "autonomy": return try autonomyRoute(request, parts: parts)
        case "mail" where parts.dropFirst().first == "send": return try mailSendRoute(request, parts: parts)
        case "mail": return try mailAutomationsRoute(request, parts: parts)
        case "watches": return try watchesRoute(request, parts: parts)
        case "goals", "activity": return try goalsRoute(request, parts: parts)
        case "projects": return try projectsRoute(request, parts: parts)
        case "accounts": return try accountsRoute(request, parts: parts)
        case "portrait": return try portraitRoute(request, parts: parts)
        case "dreams": return try dreamsRoute(request, parts: parts)
        case "chat": return try chatRoute(request, parts: Array(parts.dropFirst()))
        default: throw .notFound
        }
    }

    // MARK: Helpers

    /// The hub's `412` always carries the item as it is now, so an injected one gets it too.
    private func injected(_ error: APIError, for request: MockRequest) -> APIError {
        guard case .changedElsewhere(current: .none) = error, request.segments.count >= 2 else { return error }
        let id = request.segments[1]
        let item: (any Encodable)? =
            switch request.segments[0] {
            case "reminders": db.reminders.first { $0.id == id }
            case "handoffs": db.handoffs.first { $0.id == id }
            case "guides": db.guides.first { $0.id == id }
            default: nil
            }
        guard let item, let data = try? HubJSON.encoder().encode(item),
            let current = try? JSONDecoder().decode(JSONValue.self, from: data)
        else { return error }
        return .changedElsewhere(current: current)
    }

    /// The path with every segment that is not a route word replaced by `*`: `prs/widgets-412/ack` → `prs/*/ack`.
    /// Swift has no array patterns, so routes switch on this and read their ids by position.
    static func shape(_ parts: [String], words: Set<String>) -> String {
        parts.map { words.contains($0) ? $0 : "*" }.joined(separator: "/")
    }

    /// `*` matches one path segment, or a whole method.
    static func matches(_ route: String, pattern: String) -> Bool {
        let routeParts = route.split(separator: " ", maxSplits: 1).map(String.init)
        let patternParts = pattern.split(separator: " ", maxSplits: 1).map(String.init)
        guard routeParts.count == 2, patternParts.count == 2 else { return false }
        if patternParts[0] != "*" && patternParts[0].uppercased() != routeParts[0] { return false }
        if patternParts[1] == "*" { return true }
        let a = routeParts[1].split(separator: "/")
        let b = patternParts[1].split(separator: "/")
        guard a.count == b.count else { return false }
        return zip(a, b).allSatisfy { $1 == "*" || $0 == $1 }
    }

    /// `"abc"` or `W/"abc"` → `abc`.
    static func unquote(_ value: String) -> String {
        var tag = value.trimmingCharacters(in: .whitespaces)
        if tag.hasPrefix("W/") { tag.removeFirst(2) }
        return tag.trimmingCharacters(in: CharacterSet(charactersIn: "\""))
    }

    /// The overview's `generated_at` moves every second with the live clock; the ETag leaves it out
    /// so an unchanged overview still answers `304`.
    static func withoutGeneratedAt(_ body: Data) -> Data {
        guard let text = String(data: body, encoding: .utf8), text.contains("\"generated_at\"") else { return body }
        return Data(text.replacing(/"generated_at":"[^"]*"/, with: "").utf8)
    }

    static func digest(_ data: Data) -> String {
        SHA256.hash(data: data).prefix(8).map { String(format: "%02x", $0) }.joined()
    }
}

// MARK: Request and response

struct MockRequest: Sendable {
    var method: String
    var path: String
    var segments: [String]
    var query: [String: [String]]
    var body: Data?

    init(_ request: URLRequest) {
        method = request.httpMethod ?? "GET"
        let components = request.url.flatMap { URLComponents(url: $0, resolvingAgainstBaseURL: false) }
        let full = components?.percentEncodedPath ?? "/"
        let relative = full.hasPrefix("/hub/v1") ? String(full.dropFirst("/hub/v1".count)) : full
        path = relative.isEmpty ? "/" : relative
        // Split before decoding, so an id holding an encoded `/` stays one segment.
        segments = path.split(separator: "/").map { $0.removingPercentEncoding ?? String($0) }
        var query: [String: [String]] = [:]
        for item in components?.queryItems ?? [] {
            query[item.name, default: []].append(item.value ?? "")
        }
        self.query = query
        body = request.httpBody
    }

    func value(_ name: String) -> String? { query[name]?.last }

    func values(_ name: String) -> [String] { query[name] ?? [] }

    func decode<T: Decodable>(_ type: T.Type) throws(APIError) -> T {
        guard let body, !body.isEmpty else { throw .badRequest(detail: "missing body") }
        do {
            return try HubJSON.decoder().decode(type, from: body)
        } catch {
            throw .invalid(field: nil, detail: "body does not match \(type)")
        }
    }

    func space() throws(APIError) -> Scope {
        guard let raw = value("space") else { return .all }
        guard let space = Scope(rawValue: raw) else { throw .badRequest(detail: "unknown space") }
        return space
    }
}

struct MockResponse: Sendable {
    var status: Int
    var body: Data
    var contentType = "application/json"
    var etag: String?
    var headers: [String: String] = [:]

    init(status: Int, body: Data, contentType: String = "application/json", etag: String? = nil) {
        self.status = status
        self.body = body
        self.contentType = contentType
        self.etag = etag
    }

    /// The models spell their snake_case keys out; the mock's own answer types (`…Out`) rely on
    /// the key strategy, which leaves the models' keys as they are.
    static func json(_ value: some Encodable, status: Int = 200) -> MockResponse {
        let encoder = HubJSON.encoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        return MockResponse(status: status, body: (try? encoder.encode(value)) ?? Data("{}".utf8))
    }

    static let noContent = MockResponse(status: 204, body: Data())

    static func error(_ error: APIError) -> MockResponse {
        guard let http = error.httpRepresentation else { return MockResponse(status: 500, body: Data()) }
        var response = MockResponse(status: http.status, body: http.body)
        response.headers = http.headers
        return response
    }
}
