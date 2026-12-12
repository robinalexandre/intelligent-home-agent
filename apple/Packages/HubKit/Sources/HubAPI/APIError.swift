import Foundation
import HubCore

/// Every way a request can fail, from the API's `code`s (`docs/hub-api.md` §1.1) and the network.
///
/// The French copy for each case lives in `HubDesign.ErrorCopy`, never here.
public enum APIError: Error, Sendable, Hashable {
    case badRequest(detail: String)
    /// 401. The client has already told its owner, which flips the pairing to revoked.
    case unauthorized
    case forbidden
    case notFound
    /// 409: editing a handoff that has `run`.
    case runsByItself
    /// 409: a host action on an Azure DevOps item.
    case hostUnreachable
    /// 409: GitHub answered no to a host action; `detail` is GitHub's reason, shown as is.
    case hostRefused(detail: String)
    /// 409: every file name tried for a new or moved note is taken.
    case nameTaken
    /// 409 on session ingest. The app never sends one; kept so the enum covers every code.
    case gap(expectedFromLine: Int)
    /// 412: `If-Match` did not match. `current` is the item as it is now; see `currentItem(as:)`.
    case changedElsewhere(current: JSONValue?)
    case tooLarge
    /// 422. `field` names the form field when there is one.
    case invalid(field: String?, detail: String)
    case rateLimited(retryAfter: Duration?)
    /// 502: GitHub, the config repo or kb did not answer.
    case upstream(detail: String)
    /// 503: a feature that needs a server setting (APNs, host actions).
    case disabled(detail: String)
    /// An envelope whose `code` this build does not know, or an answer with no hub envelope at all
    /// (`code` nil): the reverse proxy or a gateway answered while the agent is down or restarting.
    case server(status: Int, code: String?, detail: String?)
    /// No network path at all.
    case offline
    /// The network is up but the server did not answer in time, or could not be reached.
    case timedOut
    /// No token in the Keychain: the device was never paired, or it was unpaired.
    case notPaired
    /// The answer arrived but did not decode into the expected model.
    case decoding(description: String)
    /// The request body could not be encoded (a non-finite number, say). Nothing was sent.
    case encoding(description: String)
    case transport(description: String)
    case cancelled

    /// The API's `code`, or a local name for the cases the server never sends.
    public var code: String {
        switch self {
        case .badRequest: "bad_request"
        case .unauthorized: "unauthorized"
        case .forbidden: "forbidden"
        case .notFound: "not_found"
        case .runsByItself: "runs_by_itself"
        case .hostUnreachable: "host_unreachable"
        case .hostRefused: "host_refused"
        case .nameTaken: "name_taken"
        case .gap: "gap"
        case .changedElsewhere: "changed_elsewhere"
        case .tooLarge: "too_large"
        case .invalid: "invalid"
        case .rateLimited: "rate_limited"
        case .upstream: "upstream"
        case .disabled: "disabled"
        case .server(_, let code, _): code ?? "server"
        case .offline: "offline"
        case .timedOut: "timed_out"
        case .notPaired: "not_paired"
        case .decoding: "decoding"
        case .encoding: "encoding"
        case .transport: "transport"
        case .cancelled: "cancelled"
        }
    }

    public var status: Int? {
        switch self {
        case .badRequest: 400
        case .unauthorized: 401
        case .forbidden: 403
        case .notFound: 404
        case .runsByItself, .hostUnreachable, .hostRefused, .nameTaken, .gap: 409
        case .changedElsewhere: 412
        case .tooLarge: 413
        case .invalid: 422
        case .rateLimited: 429
        case .upstream: 502
        case .disabled: 503
        case .server(let status, _, _): status
        case .offline, .timedOut, .notPaired, .decoding, .encoding, .transport, .cancelled: nil
        }
    }

    /// What the outbox does with a write that failed this way (ARCHITECTURE §5).
    public enum Disposition: Sendable, Hashable {
        /// Keep the entry and send it again on the next flush.
        case retryLater
        /// Stop retrying; the entry shows "Réessayer" and "Abandonner".
        case failed
        /// Stop everything until the device is paired again.
        case stop
    }

    public var disposition: Disposition {
        switch self {
        case .offline, .timedOut, .transport, .rateLimited, .upstream, .disabled:
            return .retryLater
        case .unauthorized, .notPaired:
            return .stop
        case .server(let status, let code, _):
            if status == 408 || status == 429 || status >= 500 { return .retryLater }
            // A 404 the hub did not write is the proxy answering while the agent restarts.
            return status == 404 && code == nil ? .retryLater : .failed
        case .cancelled:
            return .retryLater
        default:
            return .failed
        }
    }

    /// The device has no way to the server right now: the screen shows its cached copy with the
    /// offline banner. It says nothing about writes; a store asks `queuesWrite` for those.
    public var isConnectivity: Bool {
        switch self {
        case .offline, .timedOut: true
        default: false
        }
    }

    /// A first-attempt write that failed this way goes to the outbox instead of being reverted
    /// (ARCHITECTURE §4): the request never reached the hub, or only the reverse proxy answered
    /// while the agent is down or restarting (a bare `404`, `502` or `503`). An answer from the hub
    /// itself, `upstream` and `rate_limited` included, is shown to the user and the change reverted.
    public var queuesWrite: Bool {
        switch self {
        case .offline, .timedOut, .transport: true
        case .server(_, nil, _): disposition == .retryLater
        default: false
        }
    }

    /// Decodes the `current` item of a `412` as the model of the screen that sent the write.
    public func currentItem<T: Decodable>(as type: T.Type) -> T? {
        guard case .changedElsewhere(let current?) = self else { return nil }
        return try? current.decode(as: type)
    }

    /// The server's sentence about one field of a form, when it refused that field.
    public func problem(on field: String) -> String? {
        guard case .invalid(let name?, let detail) = self, name == field else { return nil }
        return detail
    }
}

// MARK: Reading an error answer

/// Read leniently: a field of an unexpected type is dropped, so a `detail` list (FastAPI's
/// default `422`) or a `field` that is not a string never costs the envelope its `code`.
struct ErrorEnvelope: Decodable {
    var detail: String?
    var code: String?
    var field: String?
    var current: JSONValue?
    var expectedFromLine: Int?

    enum CodingKeys: String, CodingKey {
        case detail, code, field, current
        case expectedFromLine = "expected_from_line"
    }

    init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        detail = try? container.decodeIfPresent(String.self, forKey: .detail)
        code = try? container.decodeIfPresent(String.self, forKey: .code)
        field = try? container.decodeIfPresent(String.self, forKey: .field)
        current = try? container.decodeIfPresent(JSONValue.self, forKey: .current)
        expectedFromLine = try? container.decodeIfPresent(Int.self, forKey: .expectedFromLine)
    }
}

extension APIError {
    /// Maps a non-2xx answer. Only an answer carrying the hub's envelope `code` gets a semantic
    /// case: anything else came from the reverse proxy or a gateway (`404 page not found`,
    /// `502 Bad Gateway`, `503 no available server`) and is `.server` with no code, except a bare
    /// `429`, which keeps its `Retry-After`. The envelope is read with a plain decoder so `current`
    /// keeps the server's snake_case keys for `currentItem(as:)`.
    static func from(status: Int, body: Data, retryAfter: String?) -> APIError {
        guard let envelope = try? JSONDecoder().decode(ErrorEnvelope.self, from: body), let code = envelope.code else {
            if status == 429 { return .rateLimited(retryAfter: Self.parseRetryAfter(retryAfter)) }
            return .server(status: status, code: nil, detail: nil)
        }
        let detail = envelope.detail ?? ""
        switch code {
        case "bad_request": return .badRequest(detail: detail)
        case "unauthorized": return .unauthorized
        case "forbidden": return .forbidden
        case "not_found": return .notFound
        case "runs_by_itself": return .runsByItself
        case "host_unreachable": return .hostUnreachable
        case "host_refused": return .hostRefused(detail: detail)
        case "name_taken": return .nameTaken
        case "gap": return .gap(expectedFromLine: envelope.expectedFromLine ?? 0)
        case "changed_elsewhere": return .changedElsewhere(current: envelope.current)
        case "too_large": return .tooLarge
        case "invalid": return .invalid(field: envelope.field, detail: detail)
        // §29: a followed-repositories host, or its local network, the server will not reach.
        case "host_not_allowed": return .invalid(field: envelope.field ?? "host", detail: detail)
        case "rate_limited": return .rateLimited(retryAfter: Self.parseRetryAfter(retryAfter))
        case "upstream": return .upstream(detail: detail)
        case "disabled": return .disabled(detail: detail)
        default: return .server(status: status, code: code, detail: envelope.detail)
        }
    }

    /// `Retry-After` in seconds, or as an HTTP date.
    static func parseRetryAfter(_ value: String?, now: Date = Date()) -> Duration? {
        guard let value = value?.trimmingCharacters(in: .whitespaces), !value.isEmpty else { return nil }
        if let seconds = Int(value) { return .seconds(max(0, seconds)) }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "GMT")
        formatter.dateFormat = "EEE, dd MMM yyyy HH:mm:ss zzz"
        guard let date = formatter.date(from: value) else { return nil }
        return .seconds(max(0, Int(date.timeIntervalSince(now).rounded(.up))))
    }

    static func from(urlError: URLError) -> APIError {
        switch urlError.code {
        case .notConnectedToInternet, .networkConnectionLost, .dataNotAllowed,
            .internationalRoamingOff, .callIsActive:
            return .offline
        case .timedOut, .cannotConnectToHost, .cannotFindHost, .dnsLookupFailed:
            return .timedOut
        case .cancelled:
            return .cancelled
        default:
            return .transport(description: "URLError \(urlError.code.rawValue)")
        }
    }

    /// The answer the server would send for this error: lets the mock serve an injected failure
    /// through the same decoding path as a real one.
    var httpRepresentation: (status: Int, body: Data, headers: [String: String])? {
        guard let status else { return nil }
        var object: [String: JSONValue] = ["code": .string(code)]
        var headers: [String: String] = [:]
        switch self {
        case .badRequest(let detail), .upstream(let detail), .disabled(let detail), .hostRefused(let detail):
            object["detail"] = .string(detail)
        case .invalid(let field, let detail):
            object["detail"] = .string(detail)
            object["field"] = field.map(JSONValue.string) ?? .null
        case .changedElsewhere(let current):
            object["detail"] = .string("changed elsewhere")
            object["current"] = current ?? .null
        case .gap(let line):
            object["expected_from_line"] = .number(Double(line))
        case .rateLimited(let retryAfter):
            if let retryAfter { headers["Retry-After"] = String(retryAfter.components.seconds) }
        case .server(_, let code, let detail):
            object["code"] = code.map(JSONValue.string) ?? .null
            object["detail"] = detail.map(JSONValue.string) ?? .null
        default:
            object["detail"] = .string(code)
        }
        let body = (try? JSONEncoder().encode(JSONValue.object(object))) ?? Data()
        return (status, body, headers)
    }
}

extension APIError {
    /// Why the hub refused to fill a login, when it said so (`409` with a fill code, or `403`
    /// when this device may not fill one).
    public var fillRefusal: FillRefusal? {
        guard case .server(let status, let code?, _) = self,
              let refusal = FillRefusal(rawValue: code), refusal.status == status else { return nil }
        return refusal
    }
}

/// Why the hub refused to drive a session (§8.4), as the app says it in words.
public enum SessionRemoteRefusal: String, Sendable, Hashable, CaseIterable {
    /// `403`: this device was paired with a browser's code.
    case untrustedPairing = "untrusted_pairing"
    /// `403`: this browser has no passkey.
    case noPasskey = "no_passkey"
    /// `403`: this browser needs a passkey check first.
    case passkeyRequired = "passkey_required"
    /// `409`: the app's switch for the computer is off.
    case remoteOff = "remote_off"
    /// `409`: no runner is paired for the computer.
    case noRunner = "no_runner"
    /// `409`: the computer's own switch is off.
    case computerOff = "computer_off"
    /// `409`: the computer allows no folder for a new session.
    case noRepo = "no_repo"
    /// `409`: the prompt was answered, expired or canceled meanwhile.
    case answered
    case expired
    case canceled
    /// `409`: the message already ended.
    case finished

    /// The device itself may not drive sessions: no retry helps.
    public var isTrust: Bool { self == .untrustedPairing || self == .noPasskey || self == .passkeyRequired }
}

extension APIError {
    public var sessionRemoteRefusal: SessionRemoteRefusal? {
        guard case .server(let status, let code?, _) = self, status == 403 || status == 409 else { return nil }
        return SessionRemoteRefusal(rawValue: code)
    }
}

extension APIError {
    /// Why the server refused an install with `409` (`not_latest`, `not_set_up`, `busy`, `refused`).
    public var updateRefusal: UpdateInstallRefusal? {
        guard case .server(409, let code?, _) = self else { return nil }
        return UpdateInstallRefusal(rawValue: code)
    }

    /// The server says it has no such route (`404 not_found`): an older one, or one that does not
    /// follow updates. A bare `404` is the proxy answering while the agent restarts, not this.
    public var isNotOnThisServer: Bool {
        if case .notFound = self { return true }
        return false
    }
}

extension LocationOutbox.Outcome {
    /// How a failed location report ends: a body the hub refused stays refused, anything else
    /// (no network, a timeout, the hub restarting or answering 5xx, the pairing in doubt) is
    /// tried again. A `2xx` whose answer did not decode reached the hub all the same.
    public init(_ error: APIError) {
        switch error {
        case .decoding: self = .sent
        case .invalid, .badRequest, .tooLarge, .encoding: self = .refused
        default: self = .failed
        }
    }
}
