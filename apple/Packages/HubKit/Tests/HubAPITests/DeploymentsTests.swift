import Foundation
import HubCore
import Testing

@testable import HubAPI

@Suite("GitHub deployments waiting for a review")
struct DeploymentsTests {
    private func json(_ data: Data?) -> NSDictionary {
        guard let data else { return [:] }
        return (try? JSONSerialization.jsonObject(with: data)) as? NSDictionary ?? [:]
    }

    @Test("The list is one read")
    func route() {
        let endpoint = Routes.Dev.deployments()
        #expect(endpoint.routeDescription == "GET /dev/deployments")
        #expect(endpoint.body == nil && endpoint.idempotencyKey == nil)
    }

    @Test("The answer is read leniently: unknown fields skipped, missing ones take their defaults")
    func decoding() throws {
        let body = #"""
            {"deployments": [
               {"id": "d_1a2b3c4d", "space": "pro", "url": "https://github.com/acme/widgets/actions/runs/4242",
                "owner": "acme", "repo": "widgets", "run": 4242, "workflow": "deploy", "number": 31, "branch": "main",
                "commit": "feat: ship it", "head": "3f9c0123456789abcdef0123456789abcdef0123", "actor": "ana",
                "event": "push", "created": "2026-12-12T10:00:00Z", "can_approve": true, "later": [1],
                "environments": [
                  {"id": 7, "name": "production", "url": "https://widgets.example", "can_approve": true, "wait_timer": 5,
                   "reviewers": ["jane", "team:ops"]},
                  {"id": 8, "name": "eu", "url": null, "can_approve": false, "wait_timer": 0, "reviewers": ["team:ops", "bob", 3]},
                  {"name": "no id"}
                ]},
               {"id": "d_99999999", "space": "a_new_space", "workflow": "release", "number": null, "branch": null,
                "head": "abc", "actor": null, "event": null, "created": null, "can_approve": true,
                "environments": [{"id": 1, "name": "staging", "can_approve": false}]},
               {"no_id": true}
             ],
             "can_act": true, "repos": 12, "errors": ["acme/other: GitHub HTTP 403", 4], "fetched": "2026-12-12T10:01:00Z"}
            """#
        let answer = try HubJSON.decode(DeploymentsResponse.self, from: Data(body.utf8))
        #expect(answer.deployments.map(\.id) == ["d_1a2b3c4d", "d_99999999"])
        #expect(answer.canAct && answer.repos == 12 && answer.errors == ["acme/other: GitHub HTTP 403"] && answer.fetched != nil)

        let first = try #require(answer.deployment("d_1a2b3c4d"))
        #expect(first.title == "deploy #31" && first.repoPath == "acme/widgets" && first.shortHead == "3f9c012")
        #expect(first.run == 4242 && first.branch == "main" && first.actor == "ana" && first.event == "push" && first.created != nil)
        #expect(first.canApprove && first.environments.map(\.id) == [7, 8])
        #expect(first.environments[0].waitTimer == 5 && first.environments[0].url == "https://widgets.example")
        #expect(first.environments[1].url == nil && first.environments[1].reviewers == ["team:ops", "bob"])
        #expect(first.reviewable.map(\.id) == [7])
        #expect(first.reviewers == ["jane", "team:ops", "bob"])

        let second = try #require(answer.deployment("d_99999999"))
        #expect(second.space == .perso && second.title == "release" && second.number == nil && second.branch == nil)
        #expect(second.actor == nil && second.created == nil && second.commit.isEmpty)
        // It says it may be approved, but no environment does: nothing to review.
        #expect(!second.canApprove && second.reviewable.isEmpty)

        let bare = try HubJSON.decode(DeploymentsResponse.self, from: Data("{}".utf8))
        #expect(bare.deployments.isEmpty && !bare.canAct && bare.repos == 0 && bare.errors.isEmpty && bare.fetched == nil)
        let headless = try HubJSON.decode(
            Deployment.self, from: Data(#"{"id": "d_1", "can_approve": true, "environments": [{"id": 1, "can_approve": true}]}"#.utf8))
        #expect(!headless.canApprove)
    }

    @Test("A review carries the head, the state, the comment and the environments the user may review")
    func reviewBody() throws {
        let deployment = Deployment(
            id: "d_1a2b3c4d", head: "3f9c01", canApprove: true,
            environments: [
                DeploymentEnvironment(id: 7, name: "production", canApprove: true),
                DeploymentEnvironment(id: 8, name: "eu", canApprove: false),
                DeploymentEnvironment(id: 9, name: "us", canApprove: true),
            ])
        let approve = Routes.Dev.reviewDeployment(deployment.id, DeploymentReviewRequest(deployment, state: .approved, comment: "Go"))
        #expect(approve.routeDescription == "POST /dev/deployments/d_1a2b3c4d/review")
        #expect(json(approve.body) == ["head": "3f9c01", "state": "approved", "comment": "Go", "environments": [7, 9]])
        #expect(approve.idempotencyKey?.isEmpty == false)

        let reject = Routes.Dev.reviewDeployment(
            "a b", DeploymentReviewRequest(head: "h", state: .rejected, environments: [1]), idempotencyKey: "k-1")
        #expect(reject.routeDescription == "POST /dev/deployments/a%20b/review")
        #expect(json(reject.body) == ["head": "h", "state": "rejected", "comment": "", "environments": [1]])
        #expect(reject.idempotencyKey == "k-1")

        let long = DeploymentReviewRequest(head: "h", state: .approved, comment: String(repeating: "é", count: 1_500), environments: [])
        #expect(long.comment.unicodeScalars.count == DeploymentReviewRequest.commentLimit)

        let answer = try HubJSON.decode(DeploymentReviewResponse.self, from: Data(#"{"state": "approved", "environments": [7, "x"]}"#.utf8))
        #expect(answer.state == "approved" && answer.environments == [7])
        #expect(try HubJSON.decode(DeploymentReviewResponse.self, from: Data("{}".utf8)) == DeploymentReviewResponse())
    }

    @Test("Only a hub that lists dev_deployments, with dev, shows them; an older one shows nothing of them")
    func gating() {
        #expect(HubAbout(features: ["dev", "dev_deployments"]).reviewsDeployments)
        #expect(!HubAbout(features: ["dev", "dev_pr_files", "dev_pr_actions"]).reviewsDeployments)
        #expect(!HubAbout(features: ["dev_deployments"]).reviewsDeployments)
        #expect(!HubAbout().reviewsDeployments)
        #expect(HubFeature(rawValue: "dev_deployments") == .devDeployments)
        #expect(HubFeature(linkKind: "deployment") == .devDeployments)
    }
}
