import Foundation
import HubCore
import Testing

@testable import HubAPI

@Suite("A pull request's conversation and its actions")
struct PullRequestConversationTests {
    private func json(_ data: Data?) -> NSDictionary {
        guard let data else { return [:] }
        return (try? JSONSerialization.jsonObject(with: data)) as? NSDictionary ?? [:]
    }

    @Test("The conversation is a read of one PR, its id one segment")
    func route() {
        let endpoint = Routes.Dev.conversation(pr: "widgets-412-ab12cd34")
        #expect(endpoint.routeDescription == "GET /dev/prs/widgets-412-ab12cd34/conversation")
        #expect(endpoint.body == nil && endpoint.idempotencyKey == nil)
    }

    @Test("The answer is read leniently: unknown values fall back, missing fields take their defaults")
    func decoding() throws {
        let body = #"""
            {"head": "3f9c0123456789abcdef0123456789abcdef0123", "state": "open", "draft": true, "author": "ana",
             "me": null, "can_act": true, "truncated": false, "fetched": "2026-12-12T10:00:00Z", "later": {"x": 1},
             "comments": [
               {"id": "issue/1", "kind": "issue", "author": "jane", "bot": false, "text": "Looks good", "at": "2026-12-12T09:00:00Z",
                "url": "https://github.com/o/r/pull/1#issuecomment-1", "file": null, "line": null, "start_line": null, "side": null,
                "reply_to": null, "outdated": false, "reactions": {"+1": 2, "heart": 1, "a_new_one": 3, "eyes": 0}},
               {"id": "review/7", "kind": "review", "author": "dependabot[bot]", "bot": true, "text": "Why?", "at": null,
                "file": "src/a.py", "line": 12, "start_line": 10, "side": "LEFT", "reply_to": null, "outdated": true},
               {"id": "review/8", "kind": "a_new_kind", "author": "ana", "text": "Because.", "side": "BOTH", "reply_to": "review/7"},
               {"no_id": true}
             ]}
            """#
        let talk = try HubJSON.decode(PullRequestConversation.self, from: Data(body.utf8))
        #expect(talk.head.hasPrefix("3f9c") && talk.shortHead == "3f9c012" && talk.state == .open && talk.draft)
        #expect(talk.author == "ana" && talk.me == nil && talk.canAct && !talk.truncated && talk.fetched != nil)
        #expect(talk.comments.map(\.id) == ["issue/1", "review/7", "review/8"])
        let first = talk.comments[0]
        #expect(first.kind == .issue && first.at != nil && first.url != nil && first.file == nil && first.side == nil)
        #expect(first.reactions == ["+1": 2, "heart": 1, "a_new_one": 3])
        #expect(first.shownReactions.map(\.reaction) == [.thumbsUp, .heart] && first.count(.thumbsUp) == 2)
        let review = talk.comments[1]
        #expect(review.bot && review.file == "src/a.py" && review.line == 12 && review.startLine == 10)
        #expect(review.side == .left && review.outdated && review.at == nil && review.reactions.isEmpty)
        let reply = talk.comments[2]
        #expect(reply.kind == .unknown && reply.side == nil && reply.replyTo == "review/7" && !reply.bot)
        #expect(talk.actsOnOpenPR && !talk.canReopen)

        let bare = try HubJSON.decode(PullRequestConversation.self, from: Data(#"{"state": "reopened_later", "can_act": true}"#.utf8))
        #expect(bare.head.isEmpty && bare.state == .unknown && !bare.draft && bare.comments.isEmpty)
        // No head to send back: nothing can be done.
        #expect(!bare.canAct && !bare.actsOnOpenPR)

        let closed = try HubJSON.decode(PullRequestConversation.self, from: Data(#"{"head": "abc", "state": "closed", "can_act": true}"#.utf8))
        #expect(closed.canReopen && !closed.actsOnOpenPR)
        let readOnly = try HubJSON.decode(PullRequestConversation.self, from: Data(#"{"head": "abc", "state": "open"}"#.utf8))
        #expect(!readOnly.canAct && !readOnly.actsOnOpenPR)
    }

    @Test("A review thread is its first comment and the replies naming it; conversation comments stand alone")
    func grouping() {
        let comments = [
            PullRequestComment(id: "issue/1", kind: .issue),
            PullRequestComment(id: "review/7", kind: .review, file: "a.py", line: 3),
            PullRequestComment(id: "issue/2", kind: .issue),
            PullRequestComment(id: "review/8", kind: .review, replyTo: "review/7"),
            PullRequestComment(id: "review/9", kind: .review, file: "b.py", line: 1),
            PullRequestComment(id: "review/10", kind: .review, replyTo: "review/7"),
            // Its thread was left out of the list: it stands alone.
            PullRequestComment(id: "review/12", kind: .review, replyTo: "review/11"),
            // It names a reply: it joins that reply's thread.
            PullRequestComment(id: "review/13", kind: .review, replyTo: "review/8"),
        ]
        let threads = PullRequestThread.group(comments)
        #expect(threads.map(\.id) == ["issue/1", "review/7", "issue/2", "review/9", "review/12"])
        #expect(threads[1].comments.map(\.id) == ["review/7", "review/8", "review/10", "review/13"])
        #expect(threads.map(\.isReview) == [false, true, false, true, true])
        #expect(PullRequestThread.group([]).isEmpty)
        #expect(PullRequestConversation(head: "h", comments: comments).threads == threads)
    }

    @Test("A comment carries the head and only what its target names")
    func commentBodies() {
        let conversation = Routes.Dev.comment(pr: "p", PullRequestCommentTarget.conversation.request(head: "h1", text: "Thanks"))
        #expect(conversation.routeDescription == "POST /dev/prs/p/comments")
        #expect(json(conversation.body) == ["head": "h1", "text": "Thanks"])
        #expect(conversation.idempotencyKey?.isEmpty == false)

        let reply = Routes.Dev.comment(
            pr: "p", PullRequestCommentTarget.reply(to: "review/7").request(head: "h1", text: "Done"), idempotencyKey: "k-1")
        #expect(json(reply.body) == ["head": "h1", "text": "Done", "reply_to": "review/7"])
        #expect(reply.idempotencyKey == "k-1")

        let line = Routes.Dev.comment(
            pr: "p", PullRequestCommentTarget.line(path: "src/a.py", line: 12, side: .left).request(head: "h2", text: "Gone?"))
        #expect(json(line.body) == ["head": "h2", "text": "Gone?", "path": "src/a.py", "line": 12, "side": "LEFT"])
    }

    @Test("A diff line is commented on its new number, a removed line on its old number on the left")
    func lineTargets() {
        let lines = DiffHunk(index: 0, oldStart: 10, oldLines: 2, newStart: 20, newLines: 2, lines: [" a", "-b", "+B", "\\ x"])
            .numberedLines
        #expect(PullRequestCommentTarget.line(lines[0], path: "f") == .line(path: "f", line: 20, side: .right))
        #expect(PullRequestCommentTarget.line(lines[1], path: "f") == .line(path: "f", line: 11, side: .left))
        #expect(PullRequestCommentTarget.line(lines[2], path: "f") == .line(path: "f", line: 21, side: .right))
        #expect(PullRequestCommentTarget.line(lines[3], path: "f") == nil)
    }

    @Test("A long comment is cut at 10 000 scalars, as the hub counts")
    func clipping() {
        #expect(PullRequestCommentLimits.clip("short") == "short")
        #expect(PullRequestCommentLimits.clip(String(repeating: "é", count: 12_000)).unicodeScalars.count == 10_000)
    }

    @Test("A reaction, ready or draft, close or reopen each carry the head and a key")
    func actionBodies() throws {
        let react = Routes.Dev.react(pr: "p", PullRequestReactionRequest(head: "h", on: PullRequestReactionRequest.onPullRequest, content: .thumbsUp))
        #expect(react.routeDescription == "POST /dev/prs/p/reactions")
        #expect(json(react.body) == ["head": "h", "on": "pr", "content": "+1"])
        #expect(react.idempotencyKey?.isEmpty == false)
        let onComment = Routes.Dev.react(pr: "p", PullRequestReactionRequest(head: "h", on: "review/7", content: .eyes), idempotencyKey: "k")
        #expect(json(onComment.body) == ["head": "h", "on": "review/7", "content": "eyes"] && onComment.idempotencyKey == "k")
        #expect(PullRequestReaction.allCases.map(\.rawValue) == ["+1", "-1", "laugh", "confused", "heart", "hooray", "rocket", "eyes"])

        let ready = Routes.Dev.ready(pr: "p", PullRequestReadyRequest(head: "h", draft: false))
        #expect(ready.routeDescription == "POST /dev/prs/p/ready")
        #expect(json(ready.body) == ["head": "h", "draft": false] && ready.idempotencyKey?.isEmpty == false)
        #expect(json(Routes.Dev.ready(pr: "p", PullRequestReadyRequest(head: "h", draft: true)).body) == ["head": "h", "draft": true])

        let close = Routes.Dev.state(pr: "p", PullRequestStateRequest(head: "h", state: .closed))
        #expect(close.routeDescription == "POST /dev/prs/p/state")
        #expect(json(close.body) == ["head": "h", "state": "closed"] && close.idempotencyKey?.isEmpty == false)
        #expect(json(Routes.Dev.state(pr: "p", PullRequestStateRequest(head: "h", state: .open)).body) == ["head": "h", "state": "open"])
    }

    @Test("The comment answer is read leniently")
    func commentAnswer() throws {
        let posted = try HubJSON.decode(
            PullRequestCommentResponse.self, from: Data(#"{"comment": {"id": "review/9", "kind": "review", "text": "ok"}}"#.utf8))
        #expect(posted.comment?.id == "review/9")
        #expect(try HubJSON.decode(PullRequestCommentResponse.self, from: Data(#"{"comment": {"x": 1}}"#.utf8)).comment == nil)
        #expect(try HubJSON.decode(PullRequestCommentResponse.self, from: Data("{}".utf8)).comment == nil)
    }

    @Test("Only a hub that lists dev_pr_actions, with dev, shows the conversation; an older one shows nothing of it")
    func gating() {
        #expect(HubAbout(features: ["dev", "dev_pr_actions"]).actsOnPullRequests)
        #expect(!HubAbout(features: ["dev", "dev_pr_files", "dev_to_session", "sessions"]).actsOnPullRequests)
        #expect(!HubAbout(features: ["dev_pr_actions"]).actsOnPullRequests)
        #expect(!HubAbout().actsOnPullRequests)
        #expect(HubFeature(rawValue: "dev_pr_actions") == .devPrActions)
    }
}
