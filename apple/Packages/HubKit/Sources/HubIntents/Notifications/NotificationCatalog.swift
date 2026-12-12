import Foundation
import HubCore

/// The buttons of a notification (DESIGN §11.1). The raw values are the identifiers the
/// system hands back in a response, so they never change once shipped.
public enum NotificationAction: String, CaseIterable, Sendable {
    case open = "lineup.open"
    /// "Lire", on a finished handoff: opens the note.
    case read = "lineup.read"
    case acknowledge = "lineup.ack"
    /// "Reporter à demain": an ack valid until tomorrow.
    case acknowledgeUntilTomorrow = "lineup.ack-tomorrow"
    /// "Lu", on a PR comment.
    case markRead = "lineup.mark-read"
    /// "Fusionner": opens the PR with the merge dialog, after the device is unlocked.
    case merge = "lineup.merge"
    case unfollow = "lineup.unfollow"
    case reply = "lineup.reply"
    case done = "lineup.done"
    case doneForToday = "lineup.done-today"
    case inAnHour = "lineup.snooze-hour"
    case tomorrow = "lineup.snooze-tomorrow"
    case stopTimer = "lineup.timer-stop"
    case addMinute = "lineup.timer-add-minute"
    /// "Envoyer à la session": opens the PR or the run with the message for its coding session;
    /// the send itself is a tap in that sheet.
    case sendToSession = "lineup.send-to-session"

    public var title: String {
        switch self {
        case .open: NotificationCopy.string("notifications.action.open")
        case .read: NotificationCopy.string("notifications.action.read")
        case .acknowledge: NotificationCopy.string("notifications.action.acknowledge")
        case .acknowledgeUntilTomorrow: NotificationCopy.string("notifications.action.acknowledge-tomorrow")
        case .markRead: NotificationCopy.string("notifications.action.mark-read")
        case .merge: NotificationCopy.string("notifications.action.merge")
        case .unfollow: NotificationCopy.string("notifications.action.unfollow")
        case .reply: NotificationCopy.string("notifications.action.reply")
        case .done: NotificationCopy.string("notifications.action.done")
        case .doneForToday: NotificationCopy.string("notifications.action.done-today")
        case .inAnHour: NotificationCopy.string("notifications.action.in-an-hour")
        case .tomorrow: NotificationCopy.string("notifications.action.tomorrow")
        case .stopTimer: NotificationCopy.string("notifications.action.stop-timer")
        case .addMinute: NotificationCopy.string("notifications.action.add-minute")
        case .sendToSession: NotificationCopy.string("notifications.action.send-to-session")
        }
    }

    public var systemImage: String {
        switch self {
        case .open: "arrow.up.forward.app"
        case .read: "doc.text"
        case .acknowledge: "checkmark.circle"
        case .acknowledgeUntilTomorrow: "moon.zzz"
        case .markRead: "envelope.open"
        case .merge: "arrow.triangle.merge"
        case .unfollow: "eye.slash"
        case .reply: "arrowshape.turn.up.left"
        case .done, .doneForToday: "checkmark"
        case .inAnHour: "clock.arrow.circlepath"
        case .tomorrow: "sunrise"
        case .stopTimer: "stop.fill"
        case .addMinute: "plus"
        case .sendToSession: "paperplane"
        }
    }

    /// The action brings the app to the front instead of running in the background.
    public var opensApp: Bool {
        switch self {
        case .open, .read, .merge, .sendToSession: true
        default: false
        }
    }

    /// Pro content and host actions wait for Face ID or the passcode; reminders and timers
    /// answer from the Lock Screen.
    public var needsUnlock: Bool {
        switch self {
        case .acknowledge, .acknowledgeUntilTomorrow, .markRead, .merge, .unfollow, .reply, .sendToSession: true
        default: false
        }
    }

    /// "Répondre" asks for text in the notification itself.
    public var textInput: (button: String, placeholder: String)? {
        guard self == .reply else { return nil }
        return (
            NotificationCopy.string("notifications.reply.send"),
            NotificationCopy.string("notifications.reply.placeholder")
        )
    }
}

/// A notification's category: what kind of item it is about, and so its buttons. The raw
/// values are the server's `aps.category` (`PushKind`), plus the categories the app and its
/// extension set themselves.
public enum NotificationCategory: String, CaseIterable, Sendable {
    case prAttention = "pr.attention"
    case prComment = "pr.comment"
    case prReady = "pr.ready"
    case prFinal = "pr.final"
    case reviewRequested = "review.requested"
    case runFailed = "run.failed"
    /// A GitHub deployment waits for the user's review: "Ouvrir" only, since the review sheet
    /// names the commit before anything is sent.
    case deployWaiting = "deploy.waiting"
    case issueUpdated = "issue.updated"
    case handoffNew = "handoff.new"
    case handoffNeedsYou = "handoff.needs_you"
    case handoffDone = "handoff.done"
    case reminderDue = "reminder.due"
    /// Set by the Notification Service Extension when the cached reminder repeats, so the
    /// button reads "Fait pour aujourd'hui".
    case reminderDueRepeating = "reminder.due.repeating"
    case mealEstimated = "meal.estimated"
    /// The assistant wrote in the app's chat: "Répondre" from the notification.
    case chatReply = "chat.reply"
    /// Actions wait for the user's go in the app's chat. Approving needs the card: each line is
    /// read before it runs, so the notification only opens it.
    case chatProposal = "chat.proposal"
    /// Local: a kitchen timer reached its end.
    case timerDone = "timer.done"
    /// Local: the next step of a workout while the app is in the background.
    case workoutStep = "workout.step"

    public init?(kind: PushKind) {
        self.init(rawValue: kind.rawValue)
    }

    /// The buttons, in the order of DESIGN §11.1. The system shows the first ones when space
    /// is short, so the most likely answer comes first after "Ouvrir".
    public var actions: [NotificationAction] {
        switch self {
        case .prAttention: [.open, .acknowledge, .acknowledgeUntilTomorrow, .sendToSession]
        case .prComment: [.open, .markRead, .sendToSession]
        case .prReady: [.merge, .open]
        case .prFinal, .mealEstimated, .workoutStep: []
        case .reviewRequested, .deployWaiting: [.open]
        case .runFailed: [.open, .acknowledge, .sendToSession]
        case .issueUpdated: [.open, .unfollow]
        case .handoffNew: [.open]
        case .handoffNeedsYou: [.reply, .open]
        case .handoffDone: [.read]
        case .reminderDue: [.done, .inAnHour, .tomorrow]
        case .reminderDueRepeating: [.doneForToday, .inAnHour, .tomorrow]
        case .timerDone: [.stopTimer, .addMinute]
        case .chatReply: [.reply, .open]
        case .chatProposal: [.open]
        }
    }

    public var space: Space {
        switch self {
        case .reminderDue, .reminderDueRepeating, .mealEstimated, .timerDone, .workoutStep, .chatReply, .chatProposal: .perso
        default: .pro
        }
    }

    /// What a Lock Screen with previews hidden shows instead of the body.
    public var hiddenPreviewBody: String {
        space == .pro
            ? NotificationCopy.string("notifications.hidden.pro")
            : NotificationCopy.string("notifications.hidden.perso")
    }

    /// The hub feature its item belongs to; `nil` for the app's own (a kitchen timer).
    public var feature: HubFeature? {
        switch self {
        case .prAttention, .prComment, .prReady, .prFinal, .reviewRequested, .runFailed, .issueUpdated: .dev
        case .deployWaiting: .devDeployments
        case .handoffNew, .handoffNeedsYou, .handoffDone: .handoffs
        case .reminderDue, .reminderDueRepeating: .reminders
        case .mealEstimated: .meals
        case .workoutStep: .guides
        case .chatReply, .chatProposal: .chat
        case .timerDone: nil
        }
    }

    /// Its buttons while `offers` says which features the hub serves: none for a feature turned
    /// off there, whose routes would answer `404`, and "Envoyer à la session" only where the hub
    /// offers `dev_to_session`.
    public func actions(offering offers: (HubFeature) -> Bool) -> [NotificationAction] {
        if let feature, !offers(feature) { return [] }
        return actions.filter { $0.feature.map(offers) ?? true }
    }
}

extension NotificationAction {
    /// The hub feature a button needs beyond its notification's own; `nil` for most.
    public var feature: HubFeature? {
        self == .sendToSession ? .devToSession : nil
    }
}

extension NotificationCategory {
}

extension PushPayload {
    /// The link a tap opens: the server's `url`, else one built from the kind and the id
    /// (an Azure DevOps push gets its id from `GET /notifications/{n}`).
    public var openURL: URL? {
        if let url, let parsed = URL(string: url), parsed.scheme == "hub" { return parsed }
        if kind.isChat { return URL(string: "hub://chat") }
        guard let id, let host = kind.linkHost else { return nil }
        var components = URLComponents()
        components.scheme = "hub"
        components.host = host
        components.path = "/" + id
        return components.url
    }
}

extension PushKind {
    /// The `hub://<host>/<id>` of DESIGN §3.6 for an item of this kind.
    var linkHost: String? {
        switch self {
        case .prAttention, .prComment, .prReady, .prFinal: "pr"
        case .runFailed: "run"
        case .deployWaiting: "deployment"
        case .issueUpdated: "issue"
        case .handoffNew, .handoffNeedsYou, .handoffDone: "handoff"
        case .reminderDue: "reminder"
        case .reviewRequested: "review"
        case .mealEstimated: "meals"
        case .chatReply, .chatProposal, .unknown: nil
        }
    }
}
