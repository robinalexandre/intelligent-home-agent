import Foundation
import HubCore

extension Routes.Dev {
    // A GitHub PR's conversation and its actions (hub-api.md §7.4, feature `dev_pr_actions`).
    // Every write names the head commit the app showed: a push in between answers `409 head_moved`.

    /// The comments and review threads as GitHub shows them now, with the head and `can_act`.
    public static func conversation(pr id: String) -> Endpoint<PullRequestConversation> {
        .get("/dev/prs/\(segment(id))/conversation")
    }

    /// A conversation comment, a reply in a review thread, or a line comment. One key per text:
    /// a second tap posts nothing more.
    public static func comment(
        pr id: String, _ request: PullRequestCommentRequest, idempotencyKey: String? = nil
    ) -> Endpoint<PullRequestCommentResponse> {
        keyed(Endpoint.send(.post, "/dev/prs/\(segment(id))/comments", body: request, creating: true), idempotencyKey)
    }

    public static func react(
        pr id: String, _ request: PullRequestReactionRequest, idempotencyKey: String? = nil
    ) -> Endpoint<NoContent> {
        keyed(Endpoint.send(.post, "/dev/prs/\(segment(id))/reactions", body: request, creating: true), idempotencyKey)
    }

    /// Ready for review (`draft` false) or back to draft (`draft` true).
    public static func ready(
        pr id: String, _ request: PullRequestReadyRequest, idempotencyKey: String? = nil
    ) -> Endpoint<PRResponse> {
        keyed(Endpoint.send(.post, "/dev/prs/\(segment(id))/ready", body: request, creating: true), idempotencyKey)
    }

    /// Close or reopen.
    public static func state(
        pr id: String, _ request: PullRequestStateRequest, idempotencyKey: String? = nil
    ) -> Endpoint<PRResponse> {
        keyed(Endpoint.send(.post, "/dev/prs/\(segment(id))/state", body: request, creating: true), idempotencyKey)
    }

    private static func keyed<Response>(_ endpoint: Endpoint<Response>, _ key: String?) -> Endpoint<Response> {
        key.map { endpoint.idempotencyKey($0) } ?? endpoint
    }
}

extension HubAbout {
    /// The hub reads a GitHub PR's conversation and acts in it: it lists `dev_pr_actions` (with
    /// `dev`). An older hub, or one that lists no features, shows nothing of it.
    public var actsOnPullRequests: Bool {
        guard let features else { return false }
        return [HubFeature.devPrActions, .dev].allSatisfy { features.contains($0.rawValue) }
    }
}
