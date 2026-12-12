import HubAPI
import HubCore
import SwiftUI

/// Pull requests, Revues demandées, Pipelines, Issues and the "Confier à Claude" sheet
/// (DESIGN §6.2 to §6.4).
struct DevRootView: View {
    let route: DevRoute

    var body: some View {
        switch route {
        case .pullRequests:
            PullRequestListView()
                .modifier(DevLaunchRoute())
        // A detail keeps per-item state (Nouveautés shown, the description unfolded, the
        // steps opened): a new id is a new view, whichever way the host swaps it.
        case .pullRequest(let id):
            PullRequestDetailView(id: id).id(route)
        case .checkSteps(let pullRequest, let check):
            CheckDetailView(pullRequest: pullRequest, check: check).id(route)
        case .pullRequestFiles(let id):
            PullRequestFilesView(id: id).id(route)
        case .reviews:
            ReviewListView()
        case .review(let id):
            ReviewDetailView(id: id).id(route)
        case .pipelines:
            PipelineListView()
        case .run(let id):
            RunDetailView(id: id).id(route)
        case .deployment(let id):
            DeploymentDetailView(id: id).id(route)
        case .issues:
            IssueListView()
        case .issue(let id):
            IssueDetailView(id: id).id(route)
        case .ackPullRequest(let id):
            AckSheet(subject: .pullRequest(id))
        case .snoozePullRequest(let id):
            AckSheet(subject: .pullRequest(id), asksDate: true)
        case .ackRun(let id):
            AckSheet(subject: .run(id))
        case .park(let id):
            ParkSheet(id: id)
        case .delegate(let about, let mode):
            DelegateSheet(about: about, mode: mode)
        case .sendToSession(let request):
            SendToSessionSheet(request: request)
        case .repos(let opening):
            FollowedReposScreen(opening: opening)
        }
    }
}

/// Mock mode only, for screenshots until the shell's `-HubRoute` exists (A7; delete this then):
/// `-HubDevOpen pr/<id>|review/<id>|run/<id>|issue/<id>|reviews|pipelines|issues|ack/<id>|snooze/<id>|park/<id>|delegate/<kind>/<id>`
/// opens that screen over the PR list once. `-HubDevOffline pr/<id>|run/<id>|read/<pr id>` loads
/// the fixtures, then goes offline and acks (or marks read) that item, so the write waits in the outbox under the
/// "Hors ligne" banner. `-HubDevUnfold <pr id>` (read by the PR list) starts with that row unfolded.
private struct DevLaunchRoute: ViewModifier {
    @Environment(AppModel.self) private var model
    @Environment(Router.self) private var router
    @State private var opened = false

    func body(content: Content) -> some View {
        content.task {
            guard !opened, model.mode.isMock else { return }
            opened = true
            if let offline = UserDefaults.standard.string(forKey: "HubDevOffline") {
                await Self.goOffline(queuing: offline, model)
            }
            if let value = UserDefaults.standard.string(forKey: "HubDevOpen") {
                for route in Self.routes(value) { router.open(route) }
            }
        }
    }

    private static func goOffline(queuing value: String, _ model: AppModel) async {
        guard let client = model.repository.client as? MockHubClient else { return }
        let store = model.dev
        await store.refresh()
        await client.setOffline(true)
        let parts = value.split(separator: "/").map(String.init)
        guard parts.count == 2 else { return }
        let write =
            switch parts[0] {
            case "run": store.acknowledge(run: parts[1], note: nil)
            case "read": store.markRead(pr: parts[1])
            default: store.acknowledge(pr: parts[1], until: nil, note: nil, remindOn: nil)
            }
        _ = try? await write.commit()
        await store.refresh()
    }

    static func routes(_ value: String) -> [Route] {
        let parts = value.split(separator: "/").map(String.init)
        guard let head = parts.first else { return [] }
        let id = parts.count > 1 ? parts[1] : ""
        switch head {
        case "pr": return [.dev(.pullRequest(id: id))]
        case "check": return parts.count > 2 ? [.dev(.pullRequest(id: id)), .dev(.checkSteps(pullRequest: id, check: parts[2]))] : []
        case "review": return [.dev(.review(id: id))]
        case "run": return [.dev(.run(id: id))]
        case "issue": return [.dev(.issue(id: id))]
        case "reviews": return [.dev(.reviews)]
        case "pipelines": return [.dev(.pipelines)]
        case "issues": return [.dev(.issues)]
        case "ack": return [.dev(.ackPullRequest(id: id))]
        case "snooze": return [.dev(.snoozePullRequest(id: id))]
        case "ackrun": return [.dev(.ackRun(id: id))]
        case "park": return [.dev(.park(pullRequest: id))]
        case "delegate":
            guard parts.count > 2, let kind = HandoffDraftRequest.AboutKind(rawValue: id) else { return [] }
            let mode: HandoffDraftRequest.Mode =
                switch kind {
                case .pr: .fix
                case .build: .diagnose
                case .review: .review
                case .reminder, .session: .continue
                }
            return [.dev(.delegate(.init(kind: kind, id: parts[2]), mode: mode))]
        default: return []
        }
    }
}

#if DEBUG
/// A Dev screen on the moving fixtures, for the previews below.
private struct DevPreview: View {
    let route: DevRoute
    var scheme: ColorScheme = .light

    var body: some View {
        NavigationStack { DevRootView(route: route) }
            .previewEnvironment(.devPreview())
            .preferredColorScheme(scheme)
    }
}

#Preview("Pull requests") { DevPreview(route: .pullRequests) }
#Preview("Pull requests, dark") { DevPreview(route: .pullRequests, scheme: .dark) }
#Preview("PR detail") { DevPreview(route: .pullRequest(id: "widgets-412-117f2240")) }
#Preview("PR detail, dark") { DevPreview(route: .pullRequest(id: "widgets-412-117f2240"), scheme: .dark) }
#Preview("Check steps") { DevPreview(route: .checkSteps(pullRequest: "widgets-412-117f2240", check: "build")) }
#Preview("Check steps, dark") { DevPreview(route: .checkSteps(pullRequest: "widgets-412-117f2240", check: "build"), scheme: .dark) }
#Preview("Passed check") { DevPreview(route: .checkSteps(pullRequest: "widgets-412-117f2240", check: "lint")) }
#Preview("Reviews") { DevPreview(route: .reviews) }
#Preview("Reviews, dark") { DevPreview(route: .reviews, scheme: .dark) }
#Preview("Review detail") { DevPreview(route: .review(id: "acme-gadgets-78")) }
#Preview("Review detail, dark") { DevPreview(route: .review(id: "acme-gadgets-78"), scheme: .dark) }
#Preview("Pipelines") { DevPreview(route: .pipelines) }
#Preview("Pipelines, dark") { DevPreview(route: .pipelines, scheme: .dark) }
#Preview("Run detail") { DevPreview(route: .run(id: "b_29e80fbb")) }
#Preview("Run detail, dark") { DevPreview(route: .run(id: "b_29e80fbb"), scheme: .dark) }
#Preview("Issues") { DevPreview(route: .issues) }
#Preview("Issues, dark") { DevPreview(route: .issues, scheme: .dark) }
#Preview("Followed repositories") { DevPreview(route: .repos(nil)) }
#Preview("Followed repositories, dark") { DevPreview(route: .repos(nil), scheme: .dark) }
#Preview("Issue detail") { DevPreview(route: .issue(id: "acme-widgets-9")) }
#Preview("Issue detail, dark") { DevPreview(route: .issue(id: "acme-widgets-9"), scheme: .dark) }
#Preview("Acquitter") { DevPreview(route: .ackPullRequest(id: "widgets-412-117f2240")) }
#Preview("Acquitter, dark") { DevPreview(route: .ackPullRequest(id: "widgets-412-117f2240"), scheme: .dark) }
#Preview("Acquitter le run") { DevPreview(route: .ackRun(id: "b_29e80fbb")) }
#Preview("Acquitter le run, dark") { DevPreview(route: .ackRun(id: "b_29e80fbb"), scheme: .dark) }
#Preview("Mettre de côté") { DevPreview(route: .park(pullRequest: "widgets-412-117f2240")) }
#Preview("Mettre de côté, dark") { DevPreview(route: .park(pullRequest: "widgets-412-117f2240"), scheme: .dark) }
#Preview("Confier à Claude") { DevPreview(route: .delegate(.init(kind: .pr, id: "widgets-412-117f2240"), mode: .fix)) }
#Preview("Diagnostiquer avec Claude, CI rouge") { DevPreview(route: .delegate(.init(kind: .pr, id: "widgets-412-117f2240"), mode: .diagnose)) }
#Preview("Confier à Claude, dark") { DevPreview(route: .delegate(.init(kind: .pr, id: "widgets-412-117f2240"), mode: .fix), scheme: .dark) }
#endif
