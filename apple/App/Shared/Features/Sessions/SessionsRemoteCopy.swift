import Foundation
import HubAPI
import HubCore
import HubDesign

/// The words of talking to a session from the app (`Sessions.xcstrings`, `sessions.remote.*`).
/// The hub sends states and codes only: every sentence is the app's.
enum SessionsRemoteCopy {
    static func string(_ key: String.LocalizationValue) -> String { SessionsCopy.string(key) }

    static func named(_ key: String) -> String { SessionsCopy.named(key) }

    /// A sentence of the app's that names a command in backticks, shown as code.
    static func markdown(_ text: String) -> AttributedString {
        (try? AttributedString(markdown: text)) ?? AttributedString(text)
    }

    /// What a refused write means, in plain words; a failure that is not a refusal reads as
    /// the app's usual error sentence.
    static func message(for error: APIError) -> String {
        if let refusal = error.sessionRemoteRefusal { return named("sessions.remote.refusal.\(refusal.rawValue)") }
        if case .invalid(let field?, _) = error, field == "branch" { return string("sessions.remote.new.branch.invalid") }
        return ErrorCopy.message(for: SessionsCopy.errorCase(error))
    }

    /// A computer's state in one line: ready, or what is missing, or how long it has been away.
    static func status(of machine: RemoteMachine, now: Date, ages: RelativeAge = RelativeAge()) -> String {
        if let blocker = machine.blocker { return named("sessions.remote.status.\(blocker.rawValue)") }
        if !machine.online {
            guard let seen = machine.lastPollAt else { return string("sessions.remote.status.offline.never") }
            return string("sessions.remote.status.offline \(ages.ago(seen, now: now))")
        }
        return string("sessions.remote.status.ready")
    }

    static func statusTone(of machine: RemoteMachine) -> ItemStatus {
        if machine.ready { return machine.online ? .ready : .waiting }
        return machine.enabled ? .attention : .quiet
    }

    /// A known permission mode in words; one a later hub adds, as it is named.
    static func mode(_ mode: String) -> String {
        RemoteOverview.knownModes.contains(mode) ? named("sessions.remote.mode.\(mode)") : mode
    }

    static func state(of command: RemoteCommand) -> String {
        if command.state == .queued, let held = command.held, held != .unknown {
            return named("sessions.remote.command.held.\(held.rawValue)")
        }
        if command.state == .running, command.stopRequested { return string("sessions.remote.command.stopping") }
        return named("sessions.remote.command.\(command.state.rawValue)")
    }

    static func tone(of command: RemoteCommand) -> ItemStatus {
        switch command.state {
        case .queued: .waiting
        case .running: .running
        case .done: .ready
        case .failed: .attention
        case .canceled, .expired, .unknown: .quiet
        }
    }

    static func promptTitle(_ prompt: RemotePrompt) -> String {
        switch prompt.kind {
        case .question: string("sessions.remote.prompt.question")
        case .plan: string("sessions.remote.prompt.plan")
        case .permission, .unknown: string("sessions.remote.prompt.permission")
        }
    }

    /// `project`, `local`, `runner` in words; a source a later hub adds, as it is named.
    static func source(_ source: String?) -> String? {
        guard let source, !source.isEmpty else { return nil }
        return ["project", "local", "runner"].contains(source) ? named("sessions.remote.rights.source.\(source)") : source
    }
}
