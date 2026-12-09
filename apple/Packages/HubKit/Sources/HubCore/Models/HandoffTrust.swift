import Foundation

/// Which computers run by themselves the handoffs the hub signs (`GET /handoff-trust`,
/// hub-api.md §6.2, API level 7). The app can only ask a computer: that computer alone says yes,
/// there, with its own key. Nothing in the app approves.
public struct HandoffTrust: Codable, Hashable, Sendable {
    public var signer: String
    public var fingerprint: String
    public var computers: [TrustedComputer]

    public init(signer: String = "lineup", fingerprint: String, computers: [TrustedComputer]) {
        self.signer = signer
        self.fingerprint = fingerprint
        self.computers = computers
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        signer = (try? container.decodeIfPresent(String.self, forKey: .signer)) ?? "lineup"
        fingerprint = (try? container.decodeIfPresent(String.self, forKey: .fingerprint)) ?? ""
        let raw = (try? container.decodeIfPresent([JSONValue].self, forKey: .computers)) ?? []
        // One computer this build cannot read is left out, not the list.
        computers = raw.compactMap { try? $0.decode(as: TrustedComputer.self) }
    }
}

/// One computer and what became of the last request made to it.
public struct TrustedComputer: Codable, Hashable, Sendable, Identifiable {
    public var computer: String
    public var status: Status
    /// The computer published its key (`machines/<name>.pub`).
    public var published: Bool
    public var request: TrustRequest?

    public var id: String { computer }

    public init(computer: String, status: Status, published: Bool = true, request: TrustRequest? = nil) {
        self.computer = computer
        self.status = status
        self.published = published
        self.request = request
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        computer = try container.decode(String.self, forKey: .computer)
        status = (try? container.decodeIfPresent(Status.self, forKey: .status)) ?? .unknown
        published = (try? container.decodeIfPresent(Bool.self, forKey: .published)) ?? false
        request = try? container.decodeIfPresent(TrustRequest.self, forKey: .request)
    }

    public enum Status: String, LenientEnum {
        /// Never asked.
        case none
        /// Asked, waiting for the computer.
        case waiting
        /// The computer signed the request with its own key, for the hub's current key.
        case approved
        case refused
        case withdrawn
        /// Answered for an older key of the hub: ask again.
        case outdated
        case unknown

        public static let unknownValue = Status.unknown
    }

    /// Whether the app may ask now: a request is not waiting, nor already approved.
    public var canAsk: Bool { status != .waiting && status != .approved }
}

/// The request note on that computer. The server sends no command: the lines to run there are
/// built here (`TrustCommands`), never taken from an answer.
public struct TrustRequest: Codable, Hashable, Sendable {
    public var id: String
    public var requestedAt: String?
    public var requestedBy: String?
    public var closedAt: String?

    public init(id: String, requestedAt: String? = nil, requestedBy: String? = nil, closedAt: String? = nil) {
        self.id = id
        self.requestedAt = requestedAt
        self.requestedBy = requestedBy
        self.closedAt = closedAt
    }

    enum CodingKeys: String, CodingKey {
        case id
        case requestedAt = "requested_at"
        case requestedBy = "requested_by"
        case closedAt = "closed_at"
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(String.self, forKey: .id)
        requestedAt = try? container.decodeIfPresent(String.self, forKey: .requestedAt)
        requestedBy = try? container.decodeIfPresent(String.self, forKey: .requestedBy)
        closedAt = try? container.decodeIfPresent(String.self, forKey: .closedAt)
    }
}

/// The lines the user may copy to run on the computer, from a fixed template and only from a
/// request id and the hub's fingerprint that read exactly as expected: a compromised server
/// can never make the app hand the user a command of its choosing to paste.
public struct TrustCommands: Hashable, Sendable {
    public let approve: String
    public let refuse: String

    static let runner = "bash ~/.claude/skills/handoff/handoff.sh"

    /// Nil when the id or the fingerprint is anything else than the hub writes.
    public init?(requestID: String, fingerprint: String) {
        guard requestID.wholeMatch(of: /[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9._-]{1,100}/) != nil,
            fingerprint.wholeMatch(of: /SHA256:[A-Za-z0-9+\/]{43}=*/) != nil
        else { return nil }
        let runner = Self.runner
        approve = "\(runner) trust lineup '\(fingerprint)' && \(runner) sign '\(requestID)' && \(runner) done '\(requestID)'"
        refuse = "\(runner) cancel '\(requestID)'"
    }
}

/// `POST /handoff-trust/requests` and `DELETE …/{id}` answer the computer as it stands.
public struct TrustAnswer: Codable, Hashable, Sendable {
    public var computer: TrustedComputer

    public init(computer: TrustedComputer) {
        self.computer = computer
    }
}

public struct TrustAsk: Codable, Hashable, Sendable {
    public var computer: String

    public init(computer: String) {
        self.computer = computer
    }

    enum CodingKeys: String, CodingKey {
        case computer = "for"
    }
}

extension HubAbout {
    /// The hub signs connectors in and asks computers from the app (docs/compat.md, level 7).
    public var asksComputers: Bool { level >= 7 }
}
