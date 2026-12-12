import Foundation

// Talking to a Claude Code session from the app, and starting one (docs/hub-api.md §8.4).
// Every answer is read leniently: a field of an unexpected shape falls back to its default,
// an unknown value to `unknown`, and one bad item never costs a list the others. A newer hub
// adds fields (an "always" answer, a risk flag, activity lines) that this build skips.

public struct RemoteRepo: Codable, Hashable, Sendable, Identifiable {
    /// The folder's name, never its path.
    public var id: String
    public var isDefault: Bool

    public init(id: String, isDefault: Bool = false) {
        self.id = id
        self.isDefault = isDefault
    }

    enum CodingKeys: String, CodingKey {
        case id
        case isDefault = "default"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        isDefault = (try? c.decodeIfPresent(Bool.self, forKey: .isDefault)) ?? false
    }
}

/// The computer's own switch (`session_remote.py on`), as its runner last said.
public enum ComputerSwitch: String, LenientEnum, CaseIterable {
    case on
    case off
    case unknown

    public static let unknownValue = ComputerSwitch.unknown
}

/// One computer, as the app's switch and its runner see it.
public struct RemoteMachine: Codable, Hashable, Sendable, Identifiable {
    public var machine: String
    /// The app's switch for this computer.
    public var enabled: Bool
    /// `nil` while no runner ever reported.
    public var computer: ComputerSwitch?
    /// A live runner token is paired for it.
    public var runner: Bool
    /// Its runner asked within 90 seconds.
    public var online: Bool
    public var lastPollAt: Date?
    /// The folders it allows a new session in.
    public var repos: [RemoteRepo]
    /// The coder container.
    public var coder: Bool
    public var runnerVersion: String?
    /// Enabled, computer on and a runner: sending and starting work.
    public var ready: Bool

    public init(
        machine: String, enabled: Bool = false, computer: ComputerSwitch? = nil, runner: Bool = false,
        online: Bool = false, lastPollAt: Date? = nil, repos: [RemoteRepo] = [], coder: Bool = false,
        runnerVersion: String? = nil, ready: Bool = false
    ) {
        self.machine = machine
        self.enabled = enabled
        self.computer = computer
        self.runner = runner
        self.online = online
        self.lastPollAt = lastPollAt
        self.repos = repos
        self.coder = coder
        self.runnerVersion = runnerVersion
        self.ready = ready
    }

    enum CodingKeys: String, CodingKey {
        case machine, enabled, computer, runner, online, repos, coder, ready
        case lastPollAt = "last_poll_at"
        case runnerVersion = "runner_version"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        machine = try c.decode(String.self, forKey: .machine)
        enabled = (try? c.decodeIfPresent(Bool.self, forKey: .enabled)) ?? false
        computer = try? c.decodeIfPresent(ComputerSwitch.self, forKey: .computer)
        runner = (try? c.decodeIfPresent(Bool.self, forKey: .runner)) ?? false
        online = (try? c.decodeIfPresent(Bool.self, forKey: .online)) ?? false
        lastPollAt = try? c.decodeIfPresent(Date.self, forKey: .lastPollAt)
        repos = c.lossy(RemoteRepo.self, .repos)
        coder = (try? c.decodeIfPresent(Bool.self, forKey: .coder)) ?? false
        runnerVersion = try? c.decodeIfPresent(String.self, forKey: .runnerVersion)
        ready = (try? c.decodeIfPresent(Bool.self, forKey: .ready)) ?? false
    }

    public var id: String { machine }

    /// The repository a new session starts in when none is chosen.
    public var defaultRepo: RemoteRepo? { repos.first(where: \.isDefault) ?? repos.first }

    /// What stands between this computer and a message, first missing first.
    public var blocker: RemoteBlocker? {
        if ready { return nil }
        if !enabled { return .appSwitchOff }
        if !runner { return .noRunner }
        if computer != .on { return .computerOff }
        return .notReady
    }
}

/// Why a computer cannot take a message now.
public enum RemoteBlocker: String, Hashable, Sendable, CaseIterable {
    /// The app's switch is off.
    case appSwitchOff = "app_off"
    /// No runner is paired for it.
    case noRunner = "no_runner"
    /// Its own switch is off, or its runner never said (`session_remote.py on`).
    case computerOff = "computer_off"
    /// Anything else the hub reports as not ready.
    case notReady = "not_ready"
}

/// `GET /sessions/remote`
public struct RemoteOverview: Codable, Hashable, Sendable {
    public struct QueueHours: Codable, Hashable, Sendable {
        public var `default`: Int
        public var max: Int

        public init(default: Int = 48, max: Int = 168) {
            self.default = `default`
            self.max = max
        }

        public init(from decoder: any Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            self.default = (try? c.decodeIfPresent(Int.self, forKey: .default)) ?? 48
            max = (try? c.decodeIfPresent(Int.self, forKey: .max)) ?? 168
        }

        enum CodingKeys: String, CodingKey {
            case `default`, max
        }
    }

    public var machines: [RemoteMachine]
    public var queueHours: QueueHours
    public var promptMinutes: Int
    /// The modes a message may run in (`default`, `acceptEdits`, `plan`), as the hub lists them.
    public var permissionModes: [String]

    public static let knownModes = ["default", "acceptEdits", "plan"]

    public init(
        machines: [RemoteMachine] = [], queueHours: QueueHours = QueueHours(), promptMinutes: Int = 30,
        permissionModes: [String] = RemoteOverview.knownModes
    ) {
        self.machines = machines
        self.queueHours = queueHours
        self.promptMinutes = promptMinutes
        self.permissionModes = permissionModes
    }

    enum CodingKeys: String, CodingKey {
        case machines
        case queueHours = "queue_hours"
        case promptMinutes = "prompt_minutes"
        case permissionModes = "permission_modes"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        machines = c.lossy(RemoteMachine.self, .machines)
        queueHours = (try? c.decodeIfPresent(QueueHours.self, forKey: .queueHours)) ?? QueueHours()
        promptMinutes = (try? c.decodeIfPresent(Int.self, forKey: .promptMinutes)) ?? 30
        let modes = (try? c.decodeIfPresent([String].self, forKey: .permissionModes)) ?? []
        permissionModes = modes.isEmpty ? Self.knownModes : modes
    }

    public func machine(_ name: String) -> RemoteMachine? {
        machines.first { $0.machine == name }
    }

    /// The computers a new session can start on now.
    public var ready: [RemoteMachine] { machines.filter(\.ready) }
}

/// `PUT /sessions/remote/machines/{machine}`
public struct RemoteMachineSwitch: Codable, Hashable, Sendable {
    public var enabled: Bool

    public init(enabled: Bool) {
        self.enabled = enabled
    }
}

public struct RemoteMachineAnswer: Codable, Hashable, Sendable {
    public var machine: RemoteMachine

    public init(machine: RemoteMachine) {
        self.machine = machine
    }
}

public enum RemoteCommandState: String, LenientEnum, CaseIterable {
    case queued
    case running
    case done
    case failed
    case canceled
    case expired
    case unknown

    public static let unknownValue = RemoteCommandState.unknown

    /// Waiting or running: the message can still be canceled.
    public var isActive: Bool { self == .queued || self == .running }
}

/// Why a queued message waits on its computer.
public enum RemoteCommandHeld: String, LenientEnum, CaseIterable {
    /// The session is open in a terminal there: it runs once that one ends.
    case openInTerminal = "open_in_terminal"
    /// Another message to the session runs, or the computer runs as many as it takes.
    case busy
    case unknown

    public static let unknownValue = RemoteCommandHeld.unknown
}

/// A message to a session, or a new session, queued for a computer.
public struct RemoteCommand: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var machine: String
    /// `send` or `start`.
    public var kind: String
    public var sessionID: String
    public var repo: String?
    public var branch: String?
    public var permissionMode: String?
    /// The message; `nil` once the command ended.
    public var text: String?
    public var state: RemoteCommandState
    public var held: RemoteCommandHeld?
    public var stopRequested: Bool
    public var createdAt: Date?
    public var expiresAt: Date?
    public var startedAt: Date?
    public var finishedAt: Date?
    /// Why it failed, or the last news.
    public var detail: String?
    /// The prompt waiting for the user, if any.
    public var prompt: RemotePrompt?

    public init(
        id: String, machine: String, kind: String = "send", sessionID: String, repo: String? = nil,
        branch: String? = nil, permissionMode: String? = "default", text: String? = nil,
        state: RemoteCommandState = .queued, held: RemoteCommandHeld? = nil, stopRequested: Bool = false,
        createdAt: Date? = nil, expiresAt: Date? = nil, startedAt: Date? = nil, finishedAt: Date? = nil,
        detail: String? = nil, prompt: RemotePrompt? = nil
    ) {
        self.id = id
        self.machine = machine
        self.kind = kind
        self.sessionID = sessionID
        self.repo = repo
        self.branch = branch
        self.permissionMode = permissionMode
        self.text = text
        self.state = state
        self.held = held
        self.stopRequested = stopRequested
        self.createdAt = createdAt
        self.expiresAt = expiresAt
        self.startedAt = startedAt
        self.finishedAt = finishedAt
        self.detail = detail
        self.prompt = prompt
    }

    enum CodingKeys: String, CodingKey {
        case id, machine, kind, repo, branch, text, state, held, detail, prompt
        case sessionID = "session_id"
        case permissionMode = "permission_mode"
        case stopRequested = "stop_requested"
        case createdAt = "created_at"
        case expiresAt = "expires_at"
        case startedAt = "started_at"
        case finishedAt = "finished_at"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        machine = (try? c.decodeIfPresent(String.self, forKey: .machine)) ?? ""
        kind = (try? c.decodeIfPresent(String.self, forKey: .kind)) ?? "send"
        sessionID = (try? c.decodeIfPresent(String.self, forKey: .sessionID)) ?? ""
        repo = try? c.decodeIfPresent(String.self, forKey: .repo)
        branch = try? c.decodeIfPresent(String.self, forKey: .branch)
        permissionMode = try? c.decodeIfPresent(String.self, forKey: .permissionMode)
        text = try? c.decodeIfPresent(String.self, forKey: .text)
        state = (try? c.decodeIfPresent(RemoteCommandState.self, forKey: .state)) ?? .unknown
        held = try? c.decodeIfPresent(RemoteCommandHeld.self, forKey: .held)
        stopRequested = (try? c.decodeIfPresent(Bool.self, forKey: .stopRequested)) ?? false
        createdAt = try? c.decodeIfPresent(Date.self, forKey: .createdAt)
        expiresAt = try? c.decodeIfPresent(Date.self, forKey: .expiresAt)
        startedAt = try? c.decodeIfPresent(Date.self, forKey: .startedAt)
        finishedAt = try? c.decodeIfPresent(Date.self, forKey: .finishedAt)
        detail = try? c.decodeIfPresent(String.self, forKey: .detail)
        prompt = try? c.decodeIfPresent(RemotePrompt.self, forKey: .prompt)
    }

    public var startsSession: Bool { kind == "start" }
}

public struct RemoteCommandAnswer: Codable, Hashable, Sendable {
    public var command: RemoteCommand

    public init(command: RemoteCommand) {
        self.command = command
    }
}

public struct RemoteCommandsPage: Codable, Hashable, Sendable {
    public var commands: [RemoteCommand]

    public init(commands: [RemoteCommand] = []) {
        self.commands = commands
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        commands = c.lossy(RemoteCommand.self, .commands)
    }
}

public enum RemotePromptKind: String, LenientEnum, CaseIterable {
    /// A permission prompt: Claude Code asks to run a tool.
    case permission
    /// `AskUserQuestion`: questions with choices.
    case question
    /// `ExitPlanMode`: a plan to approve.
    case plan
    case unknown

    public static let unknownValue = RemotePromptKind.unknown
}

public enum RemotePromptState: String, LenientEnum, CaseIterable {
    case pending
    case answered
    case expired
    case canceled
    case unknown

    public static let unknownValue = RemotePromptState.unknown
}

public enum RemoteDecision: String, LenientEnum, CaseIterable {
    case allow
    case deny
    case unknown

    public static let unknownValue = RemoteDecision.unknown
}

public struct RemoteQuestionOption: Codable, Hashable, Sendable, Identifiable {
    public var label: String
    public var description: String?

    public init(label: String, description: String? = nil) {
        self.label = label
        self.description = description
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        label = try c.decode(String.self, forKey: .label)
        description = try? c.decodeIfPresent(String.self, forKey: .description)
    }

    public var id: String { label }
}

public struct RemoteQuestion: Codable, Hashable, Sendable, Identifiable {
    /// The question's text, which its answer is keyed by.
    public var question: String
    public var header: String?
    public var multiSelect: Bool
    public var options: [RemoteQuestionOption]

    public init(question: String, header: String? = nil, multiSelect: Bool = false, options: [RemoteQuestionOption] = []) {
        self.question = question
        self.header = header
        self.multiSelect = multiSelect
        self.options = options
    }

    enum CodingKeys: String, CodingKey {
        case question, header, options
        case multiSelect = "multi_select"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        question = try c.decode(String.self, forKey: .question)
        header = try? c.decodeIfPresent(String.self, forKey: .header)
        multiSelect = (try? c.decodeIfPresent(Bool.self, forKey: .multiSelect)) ?? false
        options = c.lossy(RemoteQuestionOption.self, .options)
    }

    public var id: String { question }
}

/// An answer to one question: a label, several for a multiple choice, or the user's own words.
public enum RemoteAnswerValue: Codable, Hashable, Sendable {
    case one(String)
    case many([String])

    public init(from decoder: any Decoder) throws {
        let container = try decoder.singleValueContainer()
        if let many = try? container.decode([String].self) {
            self = .many(many)
        } else {
            self = .one(try container.decode(String.self))
        }
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .one(let value): try container.encode(value)
        case .many(let values): try container.encode(values)
        }
    }

    public var labels: [String] {
        switch self {
        case .one(let value): [value]
        case .many(let values): values
        }
    }
}

/// A permission prompt, a question or a plan the session waits on.
public struct RemotePrompt: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var commandID: String?
    public var sessionID: String
    public var machine: String
    public var kind: RemotePromptKind
    public var tool: String?
    /// At most 200 characters, redacted.
    public var summary: String?
    /// The command, the edit or the plan: at most 4000 characters, redacted.
    public var detail: String?
    public var questions: [RemoteQuestion]?
    public var state: RemotePromptState
    public var decision: RemoteDecision?
    public var message: String?
    public var answers: [String: RemoteAnswerValue]?
    public var createdAt: Date?
    public var expiresAt: Date?
    public var answeredAt: Date?

    public init(
        id: String, commandID: String? = nil, sessionID: String, machine: String, kind: RemotePromptKind,
        tool: String? = nil, summary: String? = nil, detail: String? = nil, questions: [RemoteQuestion]? = nil,
        state: RemotePromptState = .pending, decision: RemoteDecision? = nil, message: String? = nil,
        answers: [String: RemoteAnswerValue]? = nil, createdAt: Date? = nil, expiresAt: Date? = nil,
        answeredAt: Date? = nil
    ) {
        self.id = id
        self.commandID = commandID
        self.sessionID = sessionID
        self.machine = machine
        self.kind = kind
        self.tool = tool
        self.summary = summary
        self.detail = detail
        self.questions = questions
        self.state = state
        self.decision = decision
        self.message = message
        self.answers = answers
        self.createdAt = createdAt
        self.expiresAt = expiresAt
        self.answeredAt = answeredAt
    }

    enum CodingKeys: String, CodingKey {
        case id, machine, kind, tool, summary, detail, questions, state, decision, message, answers
        case commandID = "command_id"
        case sessionID = "session_id"
        case createdAt = "created_at"
        case expiresAt = "expires_at"
        case answeredAt = "answered_at"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        commandID = try? c.decodeIfPresent(String.self, forKey: .commandID)
        sessionID = (try? c.decodeIfPresent(String.self, forKey: .sessionID)) ?? ""
        machine = (try? c.decodeIfPresent(String.self, forKey: .machine)) ?? ""
        kind = (try? c.decodeIfPresent(RemotePromptKind.self, forKey: .kind)) ?? .unknown
        tool = try? c.decodeIfPresent(String.self, forKey: .tool)
        summary = try? c.decodeIfPresent(String.self, forKey: .summary)
        detail = try? c.decodeIfPresent(String.self, forKey: .detail)
        let questions = c.lossy(RemoteQuestion.self, .questions)
        self.questions = questions.isEmpty ? nil : questions
        state = (try? c.decodeIfPresent(RemotePromptState.self, forKey: .state)) ?? .unknown
        decision = try? c.decodeIfPresent(RemoteDecision.self, forKey: .decision)
        message = try? c.decodeIfPresent(String.self, forKey: .message)
        answers = try? c.decodeIfPresent([String: RemoteAnswerValue].self, forKey: .answers)
        createdAt = try? c.decodeIfPresent(Date.self, forKey: .createdAt)
        expiresAt = try? c.decodeIfPresent(Date.self, forKey: .expiresAt)
        answeredAt = try? c.decodeIfPresent(Date.self, forKey: .answeredAt)
    }

    /// A question card needs choices to tap; a question without any is answered in words.
    public var isQuestion: Bool { kind == .question && !(questions ?? []).isEmpty }
}

public struct RemotePromptsPage: Codable, Hashable, Sendable {
    public var prompts: [RemotePrompt]

    public init(prompts: [RemotePrompt] = []) {
        self.prompts = prompts
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        prompts = c.lossy(RemotePrompt.self, .prompts)
    }
}

public struct RemotePromptAnswer: Codable, Hashable, Sendable {
    public var prompt: RemotePrompt

    public init(prompt: RemotePrompt) {
        self.prompt = prompt
    }
}

/// `POST /sessions/remote/send`
public struct RemoteSend: Codable, Hashable, Sendable {
    public var sessionID: String
    public var text: String
    public var permissionMode: String?
    public var expiresInHours: Int?

    public init(sessionID: String, text: String, permissionMode: String? = nil, expiresInHours: Int? = nil) {
        self.sessionID = sessionID
        self.text = text
        self.permissionMode = permissionMode
        self.expiresInHours = expiresInHours
    }

    enum CodingKeys: String, CodingKey {
        case text
        case sessionID = "session_id"
        case permissionMode = "permission_mode"
        case expiresInHours = "expires_in_hours"
    }
}

/// `POST /sessions/remote/start`
public struct RemoteStart: Codable, Hashable, Sendable {
    public var machine: String
    public var repo: String?
    public var branch: String?
    public var text: String
    public var permissionMode: String?
    public var expiresInHours: Int?

    public init(
        machine: String, repo: String? = nil, branch: String? = nil, text: String, permissionMode: String? = nil,
        expiresInHours: Int? = nil
    ) {
        self.machine = machine
        self.repo = repo
        self.branch = branch
        self.text = text
        self.permissionMode = permissionMode
        self.expiresInHours = expiresInHours
    }

    enum CodingKeys: String, CodingKey {
        case machine, repo, branch, text
        case permissionMode = "permission_mode"
        case expiresInHours = "expires_in_hours"
    }

    /// The hub's rule for a branch (`valid_branch`): ASCII letters, digits and `. _ / -`,
    /// starting with a letter, a digit or `_`, at most 200 characters, no `..` or `//`, and no
    /// part that is empty, starts with a dot or ends with `.lock`.
    public static func isPlainBranch(_ name: String) -> Bool {
        guard (1...200).contains(name.count), let first = name.unicodeScalars.first else { return false }
        func letterOrDigit(_ scalar: Unicode.Scalar) -> Bool {
            scalar.isASCII && CharacterSet.alphanumerics.contains(scalar)
        }
        guard letterOrDigit(first) || first == "_" else { return false }
        guard name.unicodeScalars.allSatisfy({ letterOrDigit($0) || "._/-".unicodeScalars.contains($0) }) else { return false }
        if name.contains("..") || name.contains("//") || name.hasSuffix("/") { return false }
        return !name.split(separator: "/", omittingEmptySubsequences: false).contains { part in
            part.isEmpty || part.hasPrefix(".") || part.hasSuffix(".lock")
        }
    }
}

/// `POST /sessions/remote/prompts/{id}/answer`
public struct RemoteAnswer: Codable, Hashable, Sendable {
    /// `allow` or `deny`; kept as text so a later decision can be sent by a later build.
    public var decision: String
    /// The reason told to Claude on a deny.
    public var message: String?
    /// One answer per question, keyed by its text (a `question` allowed).
    public var answers: [String: RemoteAnswerValue]?

    public init(decision: RemoteDecision, message: String? = nil, answers: [String: RemoteAnswerValue]? = nil) {
        self.decision = decision.rawValue
        self.message = message
        self.answers = answers
    }
}

// MARK: Rights

public enum RightsRuleKind: String, LenientEnum, CaseIterable {
    case allow
    case ask
    case deny
    case unknown

    public static let unknownValue = RightsRuleKind.unknown
}

public struct RightsRule: Codable, Hashable, Sendable {
    public var kind: RightsRuleKind
    public var rule: String
    /// `project`, `local`, `runner`, or a source a later hub adds.
    public var source: String?

    public init(kind: RightsRuleKind, rule: String, source: String? = nil) {
        self.kind = kind
        self.rule = rule
        self.source = source
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        kind = (try? c.decodeIfPresent(RightsRuleKind.self, forKey: .kind)) ?? .unknown
        rule = try c.decode(String.self, forKey: .rule)
        source = try? c.decodeIfPresent(String.self, forKey: .source)
    }
}

public struct RightsHook: Codable, Hashable, Sendable {
    public var event: String
    public var matcher: String?
    public var type: String?
    public var command: String?
    public var source: String?

    public init(event: String, matcher: String? = nil, type: String? = "command", command: String? = nil, source: String? = nil) {
        self.event = event
        self.matcher = matcher
        self.type = type
        self.command = command
        self.source = source
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        event = try c.decode(String.self, forKey: .event)
        matcher = try? c.decodeIfPresent(String.self, forKey: .matcher)
        type = try? c.decodeIfPresent(String.self, forKey: .type)
        command = try? c.decodeIfPresent(String.self, forKey: .command)
        source = try? c.decodeIfPresent(String.self, forKey: .source)
    }
}

public struct RightsFile: Codable, Hashable, Sendable {
    public var source: String
    public var path: String
    public var found: Bool

    public init(source: String, path: String, found: Bool) {
        self.source = source
        self.path = path
        self.found = found
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        source = (try? c.decodeIfPresent(String.self, forKey: .source)) ?? ""
        path = try c.decode(String.self, forKey: .path)
        found = (try? c.decodeIfPresent(Bool.self, forKey: .found)) ?? false
    }
}

public struct RightsDefaultMode: Codable, Hashable, Sendable {
    public var value: String
    public var source: String?

    public init(value: String, source: String? = nil) {
        self.value = value
        self.source = source
    }
}

/// What a run from the app may do and what runs by itself in it, each with its file.
public struct SessionRights: Codable, Hashable, Sendable {
    public var permissionMode: String?
    public var defaultMode: RightsDefaultMode?
    public var permissions: [RightsRule]
    public var hooks: [RightsHook]
    public var files: [RightsFile]
    /// More than 200 rules or 50 hooks: the rest was left out.
    public var truncated: Bool

    public init(
        permissionMode: String? = nil, defaultMode: RightsDefaultMode? = nil, permissions: [RightsRule] = [],
        hooks: [RightsHook] = [], files: [RightsFile] = [], truncated: Bool = false
    ) {
        self.permissionMode = permissionMode
        self.defaultMode = defaultMode
        self.permissions = permissions
        self.hooks = hooks
        self.files = files
        self.truncated = truncated
    }

    enum CodingKeys: String, CodingKey {
        case permissions, hooks, files, truncated
        case permissionMode = "permission_mode"
        case defaultMode = "default_mode"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        permissionMode = try? c.decodeIfPresent(String.self, forKey: .permissionMode)
        defaultMode = try? c.decodeIfPresent(RightsDefaultMode.self, forKey: .defaultMode)
        permissions = c.lossy(RightsRule.self, .permissions)
        hooks = c.lossy(RightsHook.self, .hooks)
        files = c.lossy(RightsFile.self, .files)
        truncated = (try? c.decodeIfPresent(Bool.self, forKey: .truncated)) ?? false
    }

    public func rules(_ kind: RightsRuleKind) -> [RightsRule] {
        permissions.filter { $0.kind == kind }
    }
}

/// `GET /sessions/{id}/rights`
public struct SessionRightsReport: Codable, Hashable, Sendable {
    public var sessionID: String
    public var machine: String?
    public var commandID: String?
    /// When the latest run from the app started.
    public var reportedAt: Date?
    /// `nil` while no run from the app has reported.
    public var rights: SessionRights?

    public init(
        sessionID: String, machine: String? = nil, commandID: String? = nil, reportedAt: Date? = nil,
        rights: SessionRights? = nil
    ) {
        self.sessionID = sessionID
        self.machine = machine
        self.commandID = commandID
        self.reportedAt = reportedAt
        self.rights = rights
    }

    enum CodingKeys: String, CodingKey {
        case machine, rights
        case sessionID = "session_id"
        case commandID = "command_id"
        case reportedAt = "reported_at"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        sessionID = (try? c.decodeIfPresent(String.self, forKey: .sessionID)) ?? ""
        machine = try? c.decodeIfPresent(String.self, forKey: .machine)
        commandID = try? c.decodeIfPresent(String.self, forKey: .commandID)
        reportedAt = try? c.decodeIfPresent(Date.self, forKey: .reportedAt)
        rights = try? c.decodeIfPresent(SessionRights.self, forKey: .rights)
    }
}

// MARK: Lenient lists

private struct Lossy<T: Decodable>: Decodable {
    var value: T?

    init(from decoder: any Decoder) throws {
        value = try? T(from: decoder)
    }
}

extension KeyedDecodingContainer {
    /// A list of which each item that does not decode is left out; absent, null or not a list is empty.
    func lossy<T: Decodable>(_ type: T.Type, _ key: Key) -> [T] {
        ((try? decodeIfPresent([Lossy<T>].self, forKey: key)) ?? nil)?.compactMap(\.value) ?? []
    }
}
