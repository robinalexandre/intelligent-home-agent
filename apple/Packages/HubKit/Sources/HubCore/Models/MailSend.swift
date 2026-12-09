import Foundation

// Sending an email the assistant drafted, only on the user's tap on that exact email. The
// preview, the mailboxes' switches and the sends come from the hub; every name, address, subject
// and text inside them is someone's own words: shown as plain text, never as Markdown.

/// A file the email carries, as the preview lists it.
public struct ChatEmailAttachment: Codable, Hashable, Sendable {
    public var name: String
    public var type: String
    /// Bytes; `nil` when the hub does not say.
    public var size: Int?

    public init(name: String, type: String = "", size: Int? = nil) {
        self.name = name
        self.type = type
        self.size = size
    }

    enum CodingKeys: String, CodingKey {
        case name, type, size
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decode(String.self, forKey: .name)
        type = try c.decode(String.self, forKey: .type)
        let size = try c.decode(Int.self, forKey: .size)
        guard size >= 0 else {
            throw DecodingError.dataCorruptedError(forKey: .size, in: c, debugDescription: "A size is not negative.")
        }
        self.size = size
    }
}

/// The email a `send_email_draft` proposal sends, exactly as it will go: who from (its display
/// form), every recipient as a bare address, the subject, the whole text (line breaks kept) and
/// the files. `digest` names this exact email on the hub.
public struct ChatEmail: Codable, Hashable, Sendable {
    public var account: String
    public var from: String
    public var to: [String]
    public var cc: [String]
    public var bcc: [String]
    /// How many distinct people it goes to, To, Cc and Bcc together; `nil` from a hub that
    /// does not say.
    public var recipients: Int?
    public var subject: String
    public var preview: String
    public var attachments: [ChatEmailAttachment]
    public var digest: String

    public init(
        account: String = "", from: String, to: [String], cc: [String] = [], bcc: [String] = [], recipients: Int? = nil,
        subject: String, preview: String = "", attachments: [ChatEmailAttachment] = [], digest: String = ""
    ) {
        self.account = account
        self.from = from
        self.to = to
        self.cc = cc
        self.bcc = bcc
        self.recipients = recipients
        self.subject = subject
        self.preview = preview
        self.attachments = attachments
        self.digest = digest
    }

    /// The hub's count, else the distinct addresses listed.
    public var recipientCount: Int {
        recipients ?? Set((to + cc + bcc).map { $0.lowercased() }).count
    }

    enum CodingKeys: String, CodingKey {
        case account, from, to, cc, bcc, recipients, subject, preview, attachments, digest
    }

    /// Everything the digest covers is what the tap approves, so every field is read strictly: one
    /// missing or of another shape and the email is not drawn at all, so it can only be declined.
    /// A field shown empty, or a file left out, would be approved unseen. Only the count, which
    /// the lists shown give anyway, may be missing.
    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        account = try c.decode(String.self, forKey: .account)
        from = try c.decode(String.self, forKey: .from)
        to = try c.decode([String].self, forKey: .to)
        cc = try c.decode([String].self, forKey: .cc)
        bcc = try c.decode([String].self, forKey: .bcc)
        guard !(to.isEmpty && cc.isEmpty && bcc.isEmpty) else {
            throw DecodingError.dataCorruptedError(forKey: .to, in: c, debugDescription: "An email goes to someone.")
        }
        recipients = try c.decodeIfPresent(Int.self, forKey: .recipients)
        subject = try c.decode(String.self, forKey: .subject)
        preview = try c.decode(String.self, forKey: .preview)
        attachments = try c.decode([ChatEmailAttachment].self, forKey: .attachments)
        digest = try c.decode(String.self, forKey: .digest)
        guard Self.isDigest(digest) else {
            throw DecodingError.dataCorruptedError(forKey: .digest, in: c, debugDescription: "Not a card digest.")
        }
    }

    /// 64 lowercase hex digits.
    static func isDigest(_ value: String) -> Bool {
        value.utf8.count == 64 && value.utf8.allSatisfy { (0x30...0x39).contains($0) || (0x61...0x66).contains($0) }
    }
}

/// An element of a list read on its own: one of a shape this build does not know is skipped.
struct LenientElement<Value: Decodable>: Decodable {
    let value: Value?

    init(from decoder: any Decoder) throws {
        value = try? Value(from: decoder)
    }
}

/// What a proposal or a card item may say about an email it sends (§20, `mail_send`).
struct EmailSendFields {
    /// The preview, `nil` when absent or of a shape this build does not read.
    var email: ChatEmail?
    /// An `email` was there, read or not: the item sends an email and needs its own tap.
    var sendsEmail: Bool
    /// The hold of a send approved and not gone yet (`h_` + 12 hex).
    var hold: String?
    /// Until when that send can still be cancelled.
    var undoUntil: Date?

    enum Keys: String, CodingKey {
        case email, hold
        case undoUntil = "undo_until"
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: Keys.self)
        let raw = (try? c.decodeIfPresent(JSONValue.self, forKey: .email)) ?? nil
        sendsEmail = raw != nil && raw != .null
        email = sendsEmail ? (try? c.decode(ChatEmail.self, forKey: .email)) : nil
        hold = (try? c.decodeIfPresent(String.self, forKey: .hold)) ?? nil
        undoUntil = (try? c.decodeIfPresent(Date.self, forKey: .undoUntil)) ?? nil
    }
}

// MARK: The mailboxes

/// A mailbox the assistant may send from: `send` is the user's switch, off by default; a mailbox
/// that `can_send` false (no SMTP server known) says `why`, in the hub's words.
public struct MailSendAccount: Codable, Hashable, Identifiable, Sendable {
    public var name: String
    public var address: String
    public var canSend: Bool
    public var send: Bool
    public var why: String?

    public init(name: String, address: String = "", canSend: Bool = true, send: Bool = false, why: String? = nil) {
        self.name = name
        self.address = address
        self.canSend = canSend
        self.send = send
        self.why = why
    }

    public var id: String { name }

    enum CodingKeys: String, CodingKey {
        case name, address, send, why
        case canSend = "can_send"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decode(String.self, forKey: .name)
        address = (try? c.decodeIfPresent(String.self, forKey: .address)) ?? ""
        canSend = (try? c.decodeIfPresent(Bool.self, forKey: .canSend)) ?? false
        send = (try? c.decodeIfPresent(Bool.self, forKey: .send)) ?? false
        why = (try? c.decodeIfPresent(String.self, forKey: .why)) ?? nil
    }
}

/// `GET /mail/send/accounts`: every mailbox, and the limits every send keeps.
public struct MailSendAccounts: Codable, Hashable, Sendable {
    public var accounts: [MailSendAccount]
    /// Sends an hour at most, every mailbox together.
    public var perHour: Int
    /// How long after the tap a send can still be cancelled.
    public var undoSeconds: Int

    public init(accounts: [MailSendAccount] = [], perHour: Int = 10, undoSeconds: Int = 10) {
        self.accounts = accounts
        self.perHour = perHour
        self.undoSeconds = undoSeconds
    }

    enum CodingKeys: String, CodingKey {
        case accounts
        case perHour = "per_hour"
        case undoSeconds = "undo_seconds"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        accounts = ((try? c.decodeIfPresent([LenientElement<MailSendAccount>].self, forKey: .accounts)) ?? []).compactMap(\.value)
        perHour = (try? c.decodeIfPresent(Int.self, forKey: .perHour)) ?? 10
        undoSeconds = (try? c.decodeIfPresent(Int.self, forKey: .undoSeconds)) ?? 10
    }

    /// The mailboxes whose switch is on.
    public var sending: [MailSendAccount] { accounts.filter { $0.canSend && $0.send } }
}

/// `PUT /mail/send/accounts/{name}`.
public struct MailSendSwitch: Codable, Hashable, Sendable {
    public var send: Bool

    public init(send: Bool) { self.send = send }
}

public struct MailSendAccountResponse: Codable, Hashable, Sendable {
    public var account: MailSendAccount

    public init(account: MailSendAccount) { self.account = account }
}

// MARK: The sends

public enum MailSendStatus: String, LenientEnum, CaseIterable {
    case sent, failed, cancelled, held, unknown

    public static let unknownValue = MailSendStatus.unknown
}

/// Where the copy of a sent email went.
public enum MailSentCopy: String, LenientEnum, CaseIterable {
    /// In the mailbox's Sent folder.
    case saved
    /// The provider keeps it by itself (Gmail).
    case byProvider = "by_provider"
    case notSaved = "not_saved"
    case unknown

    public static let unknownValue = MailSentCopy.unknown
}

/// What became of the draft once it was sent.
public enum MailDraftFate: String, LenientEnum, CaseIterable {
    case inTrash = "in_trash"
    case kept
    case unknown

    public static let unknownValue = MailDraftFate.unknown
}

/// One send, newest first in the activity: what went (or did not) and where its copies are.
public struct MailSend: Codable, Hashable, Identifiable, Sendable {
    public var id: String
    public var at: Date?
    public var account: String
    public var from: String
    public var to: [String]
    public var cc: [String]
    public var bcc: [String]
    public var subject: String
    public var attachments: [String]
    public var status: MailSendStatus
    public var error: String?
    public var sentCopy: MailSentCopy?
    public var draft: MailDraftFate?

    public init(
        id: String, at: Date? = nil, account: String = "", from: String = "", to: [String] = [], cc: [String] = [],
        bcc: [String] = [], subject: String, attachments: [String] = [], status: MailSendStatus, error: String? = nil,
        sentCopy: MailSentCopy? = nil, draft: MailDraftFate? = nil
    ) {
        self.id = id
        self.at = at
        self.account = account
        self.from = from
        self.to = to
        self.cc = cc
        self.bcc = bcc
        self.subject = subject
        self.attachments = attachments
        self.status = status
        self.error = error
        self.sentCopy = sentCopy
        self.draft = draft
    }

    enum CodingKeys: String, CodingKey {
        case id, at, account, from, to, cc, bcc, subject, attachments, status, error, draft
        case sentCopy = "sent_copy"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        at = (try? c.decodeIfPresent(Date.self, forKey: .at)) ?? nil
        account = (try? c.decodeIfPresent(String.self, forKey: .account)) ?? ""
        from = (try? c.decodeIfPresent(String.self, forKey: .from)) ?? ""
        to = (try? c.decodeIfPresent([String].self, forKey: .to)) ?? []
        cc = (try? c.decodeIfPresent([String].self, forKey: .cc)) ?? []
        bcc = (try? c.decodeIfPresent([String].self, forKey: .bcc)) ?? []
        subject = (try? c.decodeIfPresent(String.self, forKey: .subject)) ?? ""
        attachments = (try? c.decodeIfPresent([String].self, forKey: .attachments)) ?? []
        status = (try? c.decodeIfPresent(MailSendStatus.self, forKey: .status)) ?? .unknown
        error = (try? c.decodeIfPresent(String.self, forKey: .error)) ?? nil
        sentCopy = (try? c.decodeIfPresent(MailSentCopy.self, forKey: .sentCopy)) ?? nil
        draft = (try? c.decodeIfPresent(MailDraftFate.self, forKey: .draft)) ?? nil
    }
}

/// `GET /mail/send/activity`: the sends of the last `days` days, newest first.
public struct MailSendActivity: Codable, Hashable, Sendable {
    public var days: Int
    public var sends: [MailSend]

    public init(days: Int = 30, sends: [MailSend] = []) {
        self.days = days
        self.sends = sends
    }

    enum CodingKeys: String, CodingKey {
        case days, sends
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        days = (try? c.decodeIfPresent(Int.self, forKey: .days)) ?? 30
        sends = ((try? c.decodeIfPresent([LenientElement<MailSend>].self, forKey: .sends)) ?? []).compactMap(\.value)
    }
}

public enum MailHoldState: String, LenientEnum, CaseIterable {
    case cancelled, unknown

    public static let unknownValue = MailHoldState.unknown
}

/// A send held for its last seconds after the tap.
public struct MailSendHold: Codable, Hashable, Sendable {
    public var id: String
    public var state: MailHoldState

    public init(id: String, state: MailHoldState) {
        self.id = id
        self.state = state
    }
}

/// `POST /mail/send/holds/{hold}/cancel`'s answer.
public struct MailSendHoldResponse: Codable, Hashable, Sendable {
    public var hold: MailSendHold

    public init(hold: MailSendHold) { self.hold = hold }
}
