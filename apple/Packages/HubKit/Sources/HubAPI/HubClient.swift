import Foundation
import HubCore

/// What stores, intents and extensions talk to. Two implementations: `HubClient` and `MockHubClient`.
public protocol HubClientProtocol: Sendable {
    /// Sends a request and decodes its answer.
    func send<Response: Sendable>(_ endpoint: Endpoint<Response>) async throws(APIError) -> Response

    /// A conditional `GET`: `If-None-Match` from the cached snapshot's ETag, `304` → `.notModified`.
    /// A `200` carries the decoded value and the raw body, which is what the cache stores.
    func fetch<Response: Sendable>(
        _ endpoint: Endpoint<Response>, ifNoneMatch etag: String?
    ) async throws(APIError) -> Fetched<Response>

    /// Sends a stored request as it is (the outbox's replay). Non-2xx answers throw.
    func perform(_ request: RequestDescriptor) async throws(APIError) -> RawResponse

    /// Opens a request whose answer stays open (`text/event-stream`) and hands its lines as they
    /// come, blank ones included. A non-2xx answer throws before any line. A client that cannot
    /// stream throws `APIError.streamUnsupported`, and the caller polls instead.
    func lines(_ request: RequestDescriptor, lastEventID: String?) async throws(APIError) -> AsyncThrowingStream<String, any Error>
}

extension HubClientProtocol {
    public func send<Response: Sendable>(_ endpoint: Endpoint<Response>) async throws(APIError) -> Response {
        switch try await fetch(endpoint, ifNoneMatch: nil) {
        case .modified(let value, _, _): return value
        case .notModified: throw .server(status: 304, code: nil, detail: "unexpected 304")
        }
    }

    public func lines(_ request: RequestDescriptor, lastEventID: String?) async throws(APIError) -> AsyncThrowingStream<String, any Error> {
        throw .streamUnsupported
    }
}

extension APIError {
    /// The client has no way to keep a request open (the mock, a test stub).
    public static var streamUnsupported: APIError { .server(status: 501, code: "stream_unsupported", detail: nil) }
}

/// A transport that can also keep a request open and read its body as it arrives.
public protocol HubStreamingTransport: HubTransport {
    /// The answer's head, then its body line by line; a non-2xx answer's body (64 KiB at most)
    /// comes whole in `errorBody` instead.
    func open(_ request: URLRequest) async throws -> (HTTPURLResponse, lines: AsyncThrowingStream<String, any Error>?, errorBody: Data)
}

extension URLSession: HubStreamingTransport {
    public func open(_ request: URLRequest) async throws -> (HTTPURLResponse, lines: AsyncThrowingStream<String, any Error>?, errorBody: Data) {
        let (bytes, response) = try await bytes(for: request)
        guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        guard (200..<300).contains(http.statusCode) else {
            var body = Data()
            for try await byte in bytes {
                body.append(byte)
                if body.count >= 64 * 1024 { break }
            }
            return (http, nil, body)
        }
        return (http, LineSplitter.lines(of: bytes), Data())
    }
}

/// Splits bytes into lines on `\n` (a trailing `\r` stays for the reader to drop), keeping the
/// blank lines that `AsyncBytes.lines` would skip: a server-sent event ends on one.
enum LineSplitter {
    static func lines<Bytes: AsyncSequence & Sendable>(of bytes: Bytes) -> AsyncThrowingStream<String, any Error>
    where Bytes.Element == UInt8 {
        AsyncThrowingStream { continuation in
            let task = Task {
                var line: [UInt8] = []
                do {
                    for try await byte in bytes {
                        if byte == 0x0A {
                            continuation.yield(String(decoding: line, as: UTF8.self))
                            line.removeAll(keepingCapacity: true)
                        } else {
                            line.append(byte)
                        }
                    }
                    if !line.isEmpty { continuation.yield(String(decoding: line, as: UTF8.self)) }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }
}

/// How bytes reach the server. `URLSession` in the app; a stub in tests; the mock server in mock mode.
public protocol HubTransport: Sendable {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse)
}

extension URLSession: HubTransport {
    public func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await data(for: request)
        guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        return (data, http)
    }
}

/// The client of the hub API (ARCHITECTURE §6).
public actor HubClient: HubClientProtocol {
    public struct Configuration: Sendable, Hashable {
        /// `https://<host>/hub/v1`.
        public var baseURL: URL
        public var userAgent: String

        /// `host` is the pairing's host (`hub.example.com`), with an optional port. It comes from a
        /// `hub://pair` link, so a value with a path, a query, a fragment or user info is refused, and
        /// so is a host that is not a DNS name, an IPv4 address or a bracketed IPv6 address.
        /// A value with a scheme (`http://localhost:8000`) is taken as is, for a development server:
        /// `http` is accepted for a loopback host, and for any host in a debug build. A bare loopback
        /// host (`localhost:8000`) is a development server too, so it gets `http`.
        /// `http` is accepted too for an IPv4 address of a home network (`http://192.168.1.20`): a
        /// home server its owner chose to reach without HTTPS (docs/install.md), never a public one.
        public init?(host: String, appVersion: String = "dev") {
            let trimmed = host.trimmingCharacters(in: .whitespacesAndNewlines)
            let hasScheme = trimmed.contains("://")
            let root = hasScheme ? trimmed : "https://\(trimmed)"
            guard let components = URLComponents(string: root), let name = components.percentEncodedHost,
                Self.isValidHost(name), components.user == nil, components.password == nil,
                components.query == nil, components.fragment == nil,
                components.path.isEmpty || components.path == "/",
                components.port.map({ (1...65_535).contains($0) }) ?? true,
                Self.authority(of: root) == name + (components.port.map { ":\($0)" } ?? ""),
                var scheme = components.scheme?.lowercased()
            else { return nil }
            if !hasScheme && Self.isLoopback(name) { scheme = "http" }
            switch scheme {
            case "https": break
            case "http" where Self.isLoopback(name) || Self.isHomeNetwork(name) || Self.allowsPlainHTTP: break
            default: return nil
            }
            var base = URLComponents()
            base.scheme = scheme
            base.percentEncodedHost = name
            base.port = components.port
            guard let url = base.url else { return nil }
            self.baseURL = url.appending(path: "hub/v1", directoryHint: .notDirectory)
            self.userAgent = "Lineup/\(appVersion)"
        }

        static func isLoopback(_ host: String) -> Bool {
            ["localhost", "127.0.0.1", "::1", "[::1]"].contains(host.lowercased())
        }

        /// 10/8, 172.16/12, 192.168/16 and link-local 169.254/16: the only addresses the server's
        /// install serves plain HTTP on (deploy/install.sh), and the ranges the apps' Info.plist
        /// lets ATS load over HTTP (`NSExceptionDomains`, iOS 17 and macOS 14 and later).
        public static func isHomeNetwork(_ host: String) -> Bool {
            guard host.wholeMatch(of: /\d+\.\d+\.\d+\.\d+/) != nil else { return false }
            let parts = host.split(separator: ".").compactMap { Int($0) }
            guard parts.count == 4, parts.allSatisfy({ $0 <= 255 }) else { return false }
            switch (parts[0], parts[1]) {
            case (10, _), (192, 168), (169, 254): return true
            case (172, 16...31): return true
            default: return false
            }
        }

        /// Reached without HTTPS: the app says so where it shows the server.
        public var isEncrypted: Bool { baseURL.scheme == "https" }

        static func isValidHost(_ host: String) -> Bool {
            if host.hasPrefix("[") {
                return host.wholeMatch(of: /\[[0-9A-Fa-f:.]+\]/) != nil && host.contains(":")
            }
            if host.wholeMatch(of: /\d+\.\d+\.\d+\.\d+/) != nil {
                return host.split(separator: ".").allSatisfy { Int($0).map { $0 <= 255 } ?? false }
            }
            let label = /[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?/
            return host.count <= 253 && host.split(separator: ".", omittingEmptySubsequences: false).allSatisfy {
                $0.wholeMatch(of: label) != nil
            }
        }

        /// What lies between `://` and the path: a trailing `:` with no port shows here only.
        private static func authority(of root: String) -> String {
            guard let range = root.range(of: "://") else { return "" }
            return String(root[range.upperBound...].prefix { $0 != "/" })
        }

        #if DEBUG
            static let allowsPlainHTTP = true
        #else
            static let allowsPlainHTTP = false
        #endif
    }

    public typealias TokenProvider = @Sendable () async -> String?
    public typealias UnauthorizedHandler = @Sendable () async -> Void

    private let configuration: Configuration
    private let transport: any HubTransport
    private let token: TokenProvider
    private let onUnauthorized: UnauthorizedHandler

    public init(
        configuration: Configuration,
        transport: any HubTransport = HubClient.defaultSession,
        token: @escaping TokenProvider,
        onUnauthorized: @escaping UnauthorizedHandler = {}
    ) {
        self.configuration = configuration
        self.transport = transport
        self.token = token
        self.onUnauthorized = onUnauthorized
    }

    /// No cookies, no shared URL cache: answers are `no-store`, the app keeps its own snapshots.
    public static let defaultSession: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpCookieStorage = nil
        configuration.urlCache = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.waitsForConnectivity = false
        configuration.httpAdditionalHeaders = ["Accept-Encoding": "gzip"]
        return URLSession(configuration: configuration)
    }()

    public func fetch<Response: Sendable>(
        _ endpoint: Endpoint<Response>, ifNoneMatch etag: String?
    ) async throws(APIError) -> Fetched<Response> {
        let request = try await urlRequest(for: endpoint.descriptor, ifNoneMatch: etag)
        let (data, response) = try await exchange(request)
        if response.statusCode == 304 { return .notModified }
        try await check(response, data: data)
        do {
            return .modified(
                try endpoint.decodeResponse(data), etag: response.value(forHTTPHeaderField: "ETag"), body: data)
        } catch {
            throw .decoding(description: "\(endpoint.routeDescription) → \(Response.self): \(Self.describe(error))")
        }
    }

    public func perform(_ descriptor: RequestDescriptor) async throws(APIError) -> RawResponse {
        let request = try await urlRequest(for: descriptor, ifNoneMatch: nil)
        let (data, response) = try await exchange(request)
        try await check(response, data: data)
        return RawResponse(
            status: response.statusCode, body: data,
            etag: response.value(forHTTPHeaderField: "ETag"),
            contentType: response.value(forHTTPHeaderField: "Content-Type"))
    }

    public func lines(_ descriptor: RequestDescriptor, lastEventID: String?) async throws(APIError) -> AsyncThrowingStream<String, any Error> {
        guard let streaming = transport as? any HubStreamingTransport else { throw .streamUnsupported }
        var request = try await urlRequest(for: descriptor, ifNoneMatch: nil)
        if let lastEventID { request.setValue(lastEventID, forHTTPHeaderField: "Last-Event-ID") }
        let opened: (HTTPURLResponse, lines: AsyncThrowingStream<String, any Error>?, errorBody: Data)
        do {
            opened = try await streaming.open(request)
        } catch let error as URLError {
            throw APIError.from(urlError: error)
        } catch is CancellationError {
            throw .cancelled
        } catch {
            throw .transport(description: Self.describe(error))
        }
        try await check(opened.0, data: opened.errorBody)
        guard let lines = opened.lines else { throw .transport(description: "no body") }
        return lines
    }

    /// The full request for a descriptor, headers included. Internal so tests can read it.
    func urlRequest(for descriptor: RequestDescriptor, ifNoneMatch etag: String?) async throws(APIError) -> URLRequest {
        var components = URLComponents(url: configuration.baseURL, resolvingAgainstBaseURL: false)
        components?.percentEncodedPath += descriptor.path
        if !descriptor.query.isEmpty {
            components?.percentEncodedQueryItems = descriptor.query.map {
                URLQueryItem(name: Self.queryEncode($0.name), value: Self.queryEncode($0.value))
            }
        }
        guard let url = components?.url else {
            throw .transport(description: "bad path \(descriptor.path)")
        }
        if let failure = descriptor.bodyEncodingFailure { throw .encoding(description: failure) }
        var request = URLRequest(url: url, timeoutInterval: descriptor.timeoutSeconds)
        request.httpMethod = descriptor.method.rawValue
        request.setValue(descriptor.accept ?? "application/json", forHTTPHeaderField: "Accept")
        request.setValue(configuration.userAgent, forHTTPHeaderField: "User-Agent")
        // The server's error sentences (`detail`) in the app's language, not the phone's.
        request.setValue(HubLanguage.code, forHTTPHeaderField: "Accept-Language")
        if descriptor.requiresAuth {
            guard let token = await token(), !token.isEmpty else { throw .notPaired }
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        if let body = descriptor.body {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        if let etag { request.setValue(etag, forHTTPHeaderField: "If-None-Match") }
        if let rev = descriptor.ifMatch { request.setValue("\"\(rev)\"", forHTTPHeaderField: "If-Match") }
        if let key = descriptor.idempotencyKey { request.setValue(key, forHTTPHeaderField: "Idempotency-Key") }
        return request
    }

    private func exchange(_ request: URLRequest) async throws(APIError) -> (Data, HTTPURLResponse) {
        do {
            return try await transport.send(request)
        } catch let error as URLError {
            throw APIError.from(urlError: error)
        } catch is CancellationError {
            throw .cancelled
        } catch {
            throw .transport(description: Self.describe(error))
        }
    }

    private func check(_ response: HTTPURLResponse, data: Data) async throws(APIError) {
        guard !(200..<300).contains(response.statusCode) else { return }
        let error = APIError.from(
            status: response.statusCode, body: data,
            retryAfter: response.value(forHTTPHeaderField: "Retry-After"))
        if case .unauthorized = error { await onUnauthorized() }
        throw error
    }

    /// Strict query encoding: `+`, `&` and `=` are escaped so a search for "c++ & co" arrives intact.
    static func queryEncode(_ value: String) -> String {
        var allowed = CharacterSet.urlQueryAllowed
        allowed.remove(charactersIn: "+&=?#")
        return value.addingPercentEncoding(withAllowedCharacters: allowed) ?? value
    }

    /// Error descriptions never carry a response body: bodies can hold private text.
    static func describe(_ error: any Error) -> String {
        switch error {
        case DecodingError.keyNotFound(let key, let context):
            "missing \(path(context.codingPath + [key]))"
        case DecodingError.typeMismatch(let type, let context):
            "type mismatch \(type) at \(path(context.codingPath))"
        case DecodingError.valueNotFound(let type, let context):
            "null \(type) at \(path(context.codingPath))"
        case DecodingError.dataCorrupted(let context):
            "corrupted at \(path(context.codingPath))"
        default:
            String(describing: type(of: error))
        }
    }

    private static func path(_ keys: [any CodingKey]) -> String {
        keys.map { $0.intValue.map { "[\($0)]" } ?? $0.stringValue }.joined(separator: ".")
    }
}
