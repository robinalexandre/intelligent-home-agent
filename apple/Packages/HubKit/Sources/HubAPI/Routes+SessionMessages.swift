import Foundation
import HubCore

extension Routes {
    /// "Envoyer à la session" from a pull request or a pipeline run (hub-api.md §8.4): the draft
    /// the hub builds, then the user's own send or start. Feature `dev_to_session`.
    public enum SessionMessages {
        /// Reads only: the message and where it would go. Nothing is queued.
        public static func draft(_ request: SessionMessageDraftRequest) -> Endpoint<SessionMessageDraft> {
            .send(.post, "/sessions/remote/draft", body: request)
        }

        /// The message to the item's session. One key per sheet: a second tap queues nothing more.
        public static func send(_ message: SessionMessageSend, idempotencyKey: String) -> Endpoint<SessionMessageQueued> {
            Endpoint.send(.post, "/sessions/remote/send", body: message, creating: true).idempotencyKey(idempotencyKey)
        }

        /// A new session on a computer, in its folder for the repository, on the item's branch.
        public static func start(_ message: SessionMessageStart, idempotencyKey: String) -> Endpoint<SessionMessageQueued> {
            Endpoint.send(.post, "/sessions/remote/start", body: message, creating: true).idempotencyKey(idempotencyKey)
        }
    }
}

extension HubAbout {
    /// The hub builds messages for the sessions from its pull requests and runs: it lists
    /// `dev_to_session` (with `dev` and `sessions`). A hub that lists no features is not taken
    /// for one that does: an older hub shows nothing of it.
    public var sendsDevToSessions: Bool {
        guard let features else { return false }
        return [HubFeature.devToSession, .dev, .sessions].allSatisfy { features.contains($0.rawValue) }
    }

    /// The hub reads a GitHub PR's changed files: it lists `dev_pr_files` (with `dev`). An
    /// older hub, or one that lists no features, shows nothing of it.
    public var readsPullRequestFiles: Bool {
        guard let features else { return false }
        return [HubFeature.devPrFiles, .dev].allSatisfy { features.contains($0.rawValue) }
    }

    /// A hunk of those files can be explained by, or asked of, the PR's session (topic `hunk`).
    public var asksSessionsAboutHunks: Bool { sendsDevToSessions && readsPullRequestFiles }
}
