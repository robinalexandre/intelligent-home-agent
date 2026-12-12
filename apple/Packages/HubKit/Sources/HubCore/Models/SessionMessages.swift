import Foundation

/// "Envoyer à la session" (hub-api.md §8.4, `POST /sessions/remote/draft`): what a pull request
/// or a pipeline run needs, as the message its coding session gets. The hub builds the text from
/// what it already has (the failed job and its log tail, the comment, the conflict) and names
/// the session; nothing is queued until the user taps Send.
public struct SessionMessageDraftRequest: Codable, Hashable, Sendable {
    public enum AboutKind: String, Codable, Sendable, CaseIterable {
        case pr, build
    }

    public enum Topic: String, Codable, Sendable, CaseIterable {
        /// A failed CI run: a PR's failed check, or a failed pipeline run.
        case ci
        /// A review comment, named by its `Change.text`.
        case comment
        /// The PR's conflict with its base branch.
        case conflict
        /// One hunk of the PR's diff, explained or asked about (feature `dev_pr_files` too).
        case hunk
    }

    public struct About: Codable, Hashable, Sendable {
        public var kind: AboutKind
        public var id: String

        public init(kind: AboutKind, id: String) {
            self.kind = kind
            self.id = id
        }
    }

    /// A hunk as `GET /dev/prs/{id}/files` served it, with the head commit it was read at.
    public struct Hunk: Codable, Hashable, Sendable {
        public var path: String
        public var index: Int
        public var head: String

        public init(path: String, index: Int, head: String) {
            self.path = path
            self.index = index
            self.head = head
        }
    }

    public var about: About
    public var topic: Topic
    /// `ci` on a PR: the check's `name` as `GET /dev` serves it; the first failed one when absent.
    public var check: String?
    /// `comment`: the `Change.text` exactly as `GET /dev` served it.
    public var comment: String?
    /// `hunk`: the one asked about.
    public var hunk: Hunk?
    /// `hunk`: the user's own question, line breaks kept; absent to have the change explained.
    public var question: String?

    public init(
        about: About, topic: Topic, check: String? = nil, comment: String? = nil, hunk: Hunk? = nil, question: String? = nil
    ) {
        self.about = about
        self.topic = topic
        self.check = check
        self.comment = comment
        self.hunk = hunk
        self.question = question
    }

    /// A hunk of a PR's diff, explained (`question` nil or blank) or asked about.
    public static func hunk(_ hunk: Hunk, pr id: String, question: String? = nil) -> SessionMessageDraftRequest {
        let asked = question.map { SessionMessageLimits.clipQuestion($0.trimmingCharacters(in: .whitespacesAndNewlines)) }
        return SessionMessageDraftRequest(
            about: About(kind: .pr, id: id), topic: .hunk, hunk: hunk, question: asked?.isEmpty == false ? asked : nil)
    }

    /// A PR's failed check.
    public static func failedCheck(_ name: String?, pr id: String) -> SessionMessageDraftRequest {
        SessionMessageDraftRequest(about: About(kind: .pr, id: id), topic: .ci, check: name)
    }

    /// One of a PR's comment lines.
    public static func comment(_ change: Change, pr id: String) -> SessionMessageDraftRequest {
        SessionMessageDraftRequest(about: About(kind: .pr, id: id), topic: .comment, comment: change.text)
    }

    /// The PR's conflict with its base branch.
    public static func conflict(pr id: String) -> SessionMessageDraftRequest {
        SessionMessageDraftRequest(about: About(kind: .pr, id: id), topic: .conflict)
    }

    /// A failed pipeline run.
    public static func failedRun(_ id: String) -> SessionMessageDraftRequest {
        SessionMessageDraftRequest(about: About(kind: .build, id: id), topic: .ci)
    }

    /// What a PR's push most likely asks of its session, or `nil` when nothing of it can be sent:
    /// a red CI first, then a conflict, then the latest human comment. `commentFirst` (a
    /// `pr.comment` push) puts the comment first.
    public static func suggested(for pr: PullRequest, commentFirst: Bool = false) -> SessionMessageDraftRequest? {
        guard !pr.status.isFinal else { return nil }
        let red = pr.failedChecks.first.map { failedCheck($0.name, pr: pr.id) }
            ?? (pr.ciState == .failed ? failedCheck(nil, pr: pr.id) : nil)
        let conflicting = pr.conflicts ? conflict(pr: pr.id) : nil
        let latest = pr.changes.last(where: \.isHumanComment).map { comment($0, pr: pr.id) }
        let order = commentFirst ? [latest, red, conflicting] : [red, conflicting, latest]
        return order.compactMap { $0 }.first
    }

    /// A run's push: only a failed run has something to send.
    public static func suggested(for run: Build) -> SessionMessageDraftRequest? {
        run.status == .failed ? failedRun(run.id) : nil
    }
}

/// The answer of `POST /sessions/remote/draft`. Read leniently: a field of an unknown shape is
/// left out, an unknown `reason` reads as `.other` (docs/compat.md).
public struct SessionMessageDraft: Decodable, Hashable, Sendable {
    /// Why no computer can take the message.
    public enum Reason: String, LenientEnum, CaseIterable {
        /// No computer is turned on for sessions from the app, or none has a runner.
        case noComputer = "no_computer"
        /// The computers turned on offer no folder for this repository.
        case noFolder = "no_folder"
        /// The item names no branch to work on.
        case noBranch = "no_branch"
        case other

        public static let unknownValue = Reason.other
    }

    /// Where a new session can start when the item has none.
    public struct Start: Codable, Hashable, Sendable {
        public var machine: String
        public var repo: String?
        public var branch: String?

        public init(machine: String, repo: String? = nil, branch: String? = nil) {
            self.machine = machine
            self.repo = repo
            self.branch = branch
        }
    }

    public var topic: SessionMessageDraftRequest.Topic?
    /// The message, as the session will read it; the user may edit it before sending.
    public var text: String
    public var repo: String?
    public var branch: String?
    /// The item's session on a computer ready to take it.
    public var session: SessionSummary?
    /// No session: where one can start.
    public var start: Start?
    public var reason: Reason?
    /// This device may send (a trusted app, or a browser with a live passkey check).
    public var canSend: Bool
    /// Why it may not: `untrusted_pairing`, `no_passkey`, `passkey_required`.
    public var refusal: String?
    /// The mode the session must run the message in, sent as is with it: `plan` for a question
    /// about a hunk, so the session reads and answers and edits nothing.
    public var permissionMode: String?

    public init(
        topic: SessionMessageDraftRequest.Topic? = nil, text: String, repo: String? = nil, branch: String? = nil,
        session: SessionSummary? = nil, start: Start? = nil, reason: Reason? = nil, canSend: Bool = true,
        refusal: String? = nil, permissionMode: String? = nil
    ) {
        self.topic = topic
        self.text = text
        self.repo = repo
        self.branch = branch
        self.session = session
        self.start = start
        self.reason = reason
        self.canSend = canSend
        self.refusal = refusal
        self.permissionMode = permissionMode
    }

    enum CodingKeys: String, CodingKey {
        case topic, text, repo, branch, session, start, reason, refusal
        case canSend = "can_send"
        case permissionMode = "permission_mode"
    }

    /// The session answers in plan mode: it reads, it changes nothing.
    public var isReadOnly: Bool { permissionMode == "plan" }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        text = try values.decode(String.self, forKey: .text)
        let rawTopic = (try? values.decodeIfPresent(String.self, forKey: .topic)) ?? nil
        topic = rawTopic.flatMap(SessionMessageDraftRequest.Topic.init(rawValue:))
        repo = try? values.decodeIfPresent(String.self, forKey: .repo)
        branch = try? values.decodeIfPresent(String.self, forKey: .branch)
        session = try? values.decodeIfPresent(SessionSummary.self, forKey: .session)
        start = try? values.decodeIfPresent(Start.self, forKey: .start)
        reason = try? values.decodeIfPresent(Reason.self, forKey: .reason)
        // An older answer without the field: the send route decides, as it always does.
        canSend = (try? values.decodeIfPresent(Bool.self, forKey: .canSend)) ?? true
        refusal = try? values.decodeIfPresent(String.self, forKey: .refusal)
        permissionMode = (try? values.decodeIfPresent(String.self, forKey: .permissionMode))?.flatMap { $0.isEmpty ? nil : $0 }
    }

    /// Where the message goes.
    public enum Target: Hashable, Sendable {
        case session(SessionSummary)
        case start(Start)
        case nowhere(Reason)
    }

    public var target: Target {
        if let session { return .session(session) }
        if let start { return .start(start) }
        return .nowhere(reason ?? .noComputer)
    }
}

/// `POST /sessions/remote/send`: a message to an existing session.
public struct SessionMessageSend: Codable, Hashable, Sendable {
    public var sessionID: String
    public var text: String
    /// The draft's `permission_mode`, left out when it named none.
    public var permissionMode: String?

    public init(sessionID: String, text: String, permissionMode: String? = nil) {
        self.sessionID = sessionID
        self.text = text
        self.permissionMode = permissionMode
    }

    enum CodingKeys: String, CodingKey {
        case text
        case sessionID = "session_id"
        case permissionMode = "permission_mode"
    }
}

/// `POST /sessions/remote/start`: a new session in a computer's folder, on a branch.
public struct SessionMessageStart: Codable, Hashable, Sendable {
    public var machine: String
    public var repo: String?
    public var branch: String?
    public var text: String
    /// The draft's `permission_mode`, left out when it named none.
    public var permissionMode: String?

    public init(machine: String, repo: String?, branch: String?, text: String, permissionMode: String? = nil) {
        self.machine = machine
        self.repo = repo
        self.branch = branch
        self.text = text
        self.permissionMode = permissionMode
    }

    enum CodingKeys: String, CodingKey {
        case machine, repo, branch, text
        case permissionMode = "permission_mode"
    }
}

/// The `201` of send and start: the queued command, the few fields this flow reads.
public struct SessionMessageQueued: Decodable, Hashable, Sendable {
    public struct Command: Decodable, Hashable, Sendable {
        public var id: String
        public var machine: String?
        public var sessionID: String?
        public var state: String?

        enum CodingKeys: String, CodingKey {
            case id, machine, state
            case sessionID = "session_id"
        }

        public init(id: String, machine: String? = nil, sessionID: String? = nil, state: String? = nil) {
            self.id = id
            self.machine = machine
            self.sessionID = sessionID
            self.state = state
        }

        public init(from decoder: Decoder) throws {
            let values = try decoder.container(keyedBy: CodingKeys.self)
            id = try values.decode(String.self, forKey: .id)
            machine = try? values.decodeIfPresent(String.self, forKey: .machine)
            sessionID = try? values.decodeIfPresent(String.self, forKey: .sessionID)
            state = try? values.decodeIfPresent(String.self, forKey: .state)
        }
    }

    public var command: Command

    public init(command: Command) {
        self.command = command
    }
}

/// The longest message the send and start routes take.
public enum SessionMessageLimits {
    public static let text = 20_000
    /// The longest question about a hunk, counted as the hub counts: in Unicode scalars.
    public static let question = 2_000

    public static func clipQuestion(_ text: String) -> String {
        guard text.unicodeScalars.count > question else { return text }
        var scalars = String.UnicodeScalarView()
        scalars.append(contentsOf: text.unicodeScalars.prefix(question))
        return String(scalars)
    }
}
