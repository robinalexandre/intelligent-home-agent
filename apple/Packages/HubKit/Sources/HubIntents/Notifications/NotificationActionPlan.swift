import Foundation
import HubAPI
import HubCore
import HubStore

/// A write a notification button sends, with the outbox line it gets when the network is
/// away. The endpoint's response type is erased: a button only needs to know it went through.
public struct NotificationWrite: Sendable {
    public let descriptor: RequestDescriptor
    public let label: String
    private let send: @Sendable (Repository, String) async throws(APIError) -> Bool

    init<Response: Sendable>(_ endpoint: Endpoint<Response>, label: String) {
        descriptor = endpoint.descriptor
        self.label = label
        send = { repository, label throws(APIError) in
            switch try await repository.send(endpoint, label: label) {
            case .sent: false
            case .queued: true
            }
        }
    }

    /// `true` when the write went to the outbox instead of the server.
    public func run(on repository: Repository) async throws(APIError) -> Bool {
        try await send(repository, label)
    }

    /// `POST /reminders/x/done`, for tests and logs.
    public var route: String { "\(descriptor.method.rawValue) \(descriptor.path)" }
}

/// What a notification button does (DESIGN §11.1), worked out without touching the network so
/// the rules can be read and tested in one place.
public enum NotificationActionPlan: Sendable {
    /// Call the API in the background.
    case write(NotificationWrite)
    /// Bring the app forward on this link (`nil`: on its last screen).
    case open(URL?)
    /// "Fusionner": bring the app forward on the PR, then present its merge confirmation.
    case merge(URL?)
    /// "Envoyer à la session": bring the app forward on the PR or the run, then present the message
    /// for its session. Nothing is sent from the notification itself.
    case sendToSession(URL?)
    /// "Arrêter" or "+1 min" on a kitchen timer: the app's timer engine answers.
    case timer(NotificationAction, key: String)
    /// Nothing to do: an empty reply, a button that does not fit the item.
    case nothing
}

public struct NotificationActionPlanner: Sendable {
    public var now: Date
    public var timeZone: TimeZone

    public init(now: Date = .now, timeZone: TimeZone = .current) {
        self.now = now
        self.timeZone = timeZone
    }

    /// - Parameters:
    ///   - title: the notification's title, for the outbox line.
    ///   - text: what was typed in "Répondre".
    ///   - reminder: the cached reminder, when there is one: "Demain" keeps its time.
    ///   - timerKey: the kitchen timer of a local `timer.done` notification.
    public func plan(
        _ action: NotificationAction, payload: PushPayload?, title: String = "", text: String? = nil,
        reminder: Reminder? = nil, timerKey: String? = nil
    ) -> NotificationActionPlan {
        if action == .merge { return .merge(payload?.openURL) }
        if action == .sendToSession { return .sendToSession(payload?.openURL) }
        if action.opensApp { return .open(payload?.openURL) }
        if action == .stopTimer || action == .addMinute {
            return timerKey.map { .timer(action, key: $0) } ?? .nothing
        }
        if action == .reply, payload?.kind == .chatReply {
            // The user's own words to the assistant, as typed in the chat (API §20.3).
            let reply = (text ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            guard !reply.isEmpty else { return .nothing }
            let message = ChatMessageIn(text: String(reply.prefix(ChatMessageIn.textLimit)))
            return .write(NotificationWrite(Routes.Chat.send(message), label: NotificationCopy.outboxLabel(action, about: title)))
        }
        guard let payload, let id = payload.id else { return .nothing }
        let label = NotificationCopy.outboxLabel(action, about: title)
        let kind = payload.kind.attentionKind

        switch (action, kind) {
        case (.acknowledge, .pr):
            return .write(NotificationWrite(Routes.Dev.ack(pr: id), label: label))
        case (.acknowledgeUntilTomorrow, .pr):
            let request = AckRequest(until: today.adding(days: 1))
            return .write(NotificationWrite(Routes.Dev.ack(pr: id, request), label: label))
        case (.acknowledge, .build):
            return .write(NotificationWrite(Routes.Dev.ack(build: id), label: label))
        case (.markRead, .pr):
            return .write(NotificationWrite(Routes.Dev.markRead(pr: id), label: label))
        case (.unfollow, .issue):
            return .write(NotificationWrite(Routes.Dev.dismiss(issue: id), label: label))
        case (.reply, .handoff):
            let reply = (text ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            guard !reply.isEmpty else { return .nothing }
            return .write(NotificationWrite(Routes.Handoffs.reply(id, text: String(reply.prefix(6000))), label: label))
        case (.done, .reminder), (.doneForToday, .reminder):
            return .write(NotificationWrite(Routes.Reminders.done(id), label: label))
        case (.inAnHour, .reminder):
            return .write(NotificationWrite(Routes.Reminders.snooze(id, until: inAnHour.description), label: label))
        case (.tomorrow, .reminder):
            return .write(NotificationWrite(Routes.Reminders.snooze(id, until: tomorrow(keeping: reminder).description), label: label))
        default:
            return .nothing
        }
    }

    private var today: LocalDay { LocalDay.today(in: timeZone, now: now) }

    /// An hour from now, to the next whole minute.
    var inAnHour: LocalMoment {
        let later = now.addingTimeInterval(3600)
        let seconds = Calendar.current.component(.second, from: later)
        let rounded = seconds == 0 ? later : later.addingTimeInterval(TimeInterval(60 - seconds))
        return LocalMoment(day: LocalDay(rounded, in: timeZone), time: LocalTime(rounded, in: timeZone))
    }

    /// Tomorrow at the reminder's own time when it has one, else the bare day (its start).
    func tomorrow(keeping reminder: Reminder?) -> LocalMoment {
        let time = reminder?.onMoment?.time ?? reminder?.localTimes.first
        return LocalMoment(day: today.adding(days: 1), time: time)
    }
}
