import Foundation

/// `GET /about`, answered without a token: what the hub says about itself before and after
/// pairing. Every field is optional, so an older hub (or one that has no such route) still pairs:
/// the app then calls the assistant "Assistant" and finds the features by asking for them.
public struct HubAbout: Codable, Hashable, Sendable {
    /// The name the user gave the assistant on the hub ("Assistant" when unset).
    public var assistantName: String?
    /// The languages the hub speaks, most preferred first (`["en", "fr"]`).
    public var languages: [String]?
    /// The feature groups the hub serves (`HubFeature` raw values), when it lists them.
    public var features: [String]?
    /// The hub's id at the push relay, when it pushes through one (hub-api.md §11.4).
    public var relayHub: String?
    /// What the hub's API may be relied on for (docs/compat.md); absent on 1.3.0 and before.
    public var apiLevel: Int?
    /// The hub's release ("1.4.0"), told to a paired app only.
    public var version: String?

    public init(
        assistantName: String? = nil,
        languages: [String]? = nil,
        features: [String]? = nil,
        relayHub: String? = nil,
        apiLevel: Int? = nil,
        version: String? = nil
    ) {
        self.assistantName = assistantName
        self.languages = languages
        self.features = features
        self.relayHub = relayHub
        self.apiLevel = apiLevel
        self.version = version
    }

    enum CodingKeys: String, CodingKey {
        case assistantName = "assistant_name"
        case languages, features
        case relayHub = "relay_hub"
        case apiLevel = "api_level"
        case version
    }

    /// A field of a shape this app does not know is left out, never a failure: an older app
    /// keeps reading a newer hub (docs/compat.md).
    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        assistantName = try? values.decodeIfPresent(String.self, forKey: .assistantName)
        languages = try? values.decodeIfPresent([String].self, forKey: .languages)
        features = try? values.decodeIfPresent([String].self, forKey: .features)
        relayHub = try? values.decodeIfPresent(String.self, forKey: .relayHub)
        apiLevel = try? values.decodeIfPresent(Int.self, forKey: .apiLevel)
        version = try? values.decodeIfPresent(String.self, forKey: .version)
    }

    public static let defaultAssistantName = "Assistant"

    /// The API level to check before calling what a level brought: 0 for a hub that does not
    /// say (1.3.0 and before). A route still answering `404 not_found` means "not on this hub".
    public var level: Int { max(apiLevel ?? 0, 0) }

    /// The name to show: the hub's, trimmed and at most 40 characters, else "Assistant".
    public var displayName: String {
        let trimmed = (assistantName ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? Self.defaultAssistantName : String(trimmed.prefix(40))
    }
}

/// The groups of routes a hub may or may not serve. A hub built without one of them, or where
/// the user turned it off (hub-api.md §2.5), answers its routes `404 not_found` and leaves it out
/// of `/about`, and the app hides what depends on it.
public enum HubFeature: String, CaseIterable, Codable, Hashable, Sendable {
    case dev
    case reminders
    case handoffs
    case tasks
    case sessions
    case guides
    case meals
    case knowledge = "kb"
    case location
    case followups
    case sentinel
    case autonomy
    /// What the assistant learned about the user: the portrait, the memory, the guesses.
    case portrait
    /// What the assistant thought about at night.
    case dreams
    /// "Envoyer à l'assistant", "Demander à l'assistant": a request answered in the chat.
    case requests
    /// A handoff sent to a coding job.
    case jobs
    /// The chat with the assistant inside the app (§20).
    case chat
    /// Choosing the main chats, where the assistant writes by itself (Réglages › Assistant).
    case mainChannels = "main_channels"
    /// The Mails screen: the mail rules, the sender rules offered, and what they did (§25).
    case mailAutomations = "mail_automations"
    /// The Watches screen: searches and prices followed across sites (§26).
    case watches
    /// Emails the assistant drafted, sent on the user's tap on each one: the per-mailbox switch,
    /// the sends, the few seconds to cancel (Réglages › Assistant › Envoi des mails).
    case mailSend = "mail_send"
    /// The Accounts screen: every mail, calendar and contacts account, added and paused from here (§28).
    case accounts
    /// The Activity screen: long-term goals and this week at a glance (§30).
    case goals
    /// What the app reads from Apple Health, sent to this hub only (§32). iPhone and iPad.
    case appleHealth = "apple_health"
    /// Projects: long tasks planned in dated steps whose validated ones are reminders (§33).
    case projects
    /// "Envoyer à la session": a failed run, a review comment or a conflict sent to the pull
    /// request's coding session, on the user's tap (§8.4). Checked with `HubAbout.sendsDevToSessions`.
    case devToSession = "dev_to_session"
    /// Talking to a Claude Code session and starting one from the app (§8.4). Only with `sessions`.
    case sessionsRemote = "sessions_remote"
    /// A GitHub pull request's changed files and their hunks (§7.1); with `dev_to_session`, a hunk
    /// can be explained by the PR's session. Checked with `HubAbout.readsPullRequestFiles`.
    case devPrFiles = "dev_pr_files"
    /// A GitHub pull request's conversation, and acting in it: reply, comment, react, ready or
    /// draft, close and reopen (§7.4). Checked with `HubAbout.actsOnPullRequests`.
    case devPrActions = "dev_pr_actions"
    /// GitHub deployments waiting for a review, approved or rejected from the app (§7.5).
    /// Checked with `HubAbout.reviewsDeployments`.
    case devDeployments = "dev_deployments"

    /// The feature whose list or root a request path reads (`/dev`, `/kb/graph`), or `nil` for
    /// paths that are not a feature's root (an item, a write, the core routes).
    public init?(rootPath path: String) {
        switch path {
        case "/dev": self = .dev
        case "/reminders": self = .reminders
        case "/handoffs": self = .handoffs
        case "/tasks": self = .tasks
        case "/sessions": self = .sessions
        case "/guides": self = .guides
        case "/meals": self = .meals
        case "/kb/graph": self = .knowledge
        case "/location/zones": self = .location
        case "/followups": self = .followups
        case "/sentinel": self = .sentinel
        case "/autonomy": self = .autonomy
        case "/portrait": self = .portrait
        case "/dreams": self = .dreams
        case "/chat": self = .chat
        case "/main-channels": self = .mainChannels
        case "/mail/automations/rules": self = .mailAutomations
        case "/watches": self = .watches
        case "/mail/send/accounts": self = .mailSend
        case "/accounts": self = .accounts
        case "/goals", "/activity": self = .goals
        case "/health": self = .appleHealth
        case "/projects": self = .projects
        case "/sessions/remote": self = .sessionsRemote
        default: return nil
        }
    }
}
