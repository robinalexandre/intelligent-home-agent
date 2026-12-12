import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// GitHub deployments waiting for a review (DESIGN §6.4, hub-api.md §7.5, `dev_deployments`):
/// listed at the top of Pipelines, each with what it deploys and where. A reviewer the
/// environment names approves or rejects it in a sheet that names the commit, sent with that
/// commit so a push in between is refused.
enum DeploymentCopy {
    /// "Attend ta revue", or who it waits for.
    static func waiting(_ deployment: Deployment) -> String {
        if deployment.canApprove { return DevCopy.string("dev.deployment.your_review") }
        let names = deployment.reviewers
        return names.isEmpty
            ? DevCopy.string("dev.deployment.waits_for_someone")
            : DevCopy.string("dev.deployment.waits_for \(names.joined(separator: ", "))")
    }

    static func environments(_ list: [DeploymentEnvironment]) -> String {
        list.map(\.name).joined(separator: ", ")
    }
}

// MARK: - The rows at the top of Pipelines

/// `deploy #31` · `acme/widgets` · `main` · Attend ta revue · production
struct DeploymentRow: View {
    let deployment: Deployment

    var body: some View {
        ItemRow(
            deployment.title,
            titleLanguage: Locale.Language(identifier: "en"),
            leading: .status(deployment.canApprove ? .attention : .waiting),
            context: context,
            trailing: deployment.created.map { .age($0) } ?? .none,
            density: .regular
        )
    }

    private var context: [ItemRow<EmptyView>.Part] {
        var parts: [ItemRow<EmptyView>.Part] = [.ref(deployment.repo)]
        if let branch = deployment.branch { parts.append(.ref(branch)) }
        let waiting = DeploymentCopy.waiting(deployment)
        parts.append(deployment.canApprove ? .status(waiting, .attention) : .text(waiting))
        let environments = DeploymentCopy.environments(deployment.environments)
        if !environments.isEmpty { parts.append(.text(environments)) }
        return parts
    }
}

/// "Déploiements en attente": a section of Pipelines, there only while some wait.
struct WaitingDeploymentsSection: View {
    let deployments: [Deployment]

    var body: some View {
        if !deployments.isEmpty {
            Section {
                ForEach(deployments) { deployment in
                    DevRowLink(route: .dev(.deployment(id: deployment.id))) {
                        DeploymentRow(deployment: deployment)
                    }
                }
            } header: {
                DevSectionHeader(title: DevCopy.string("dev.deployments.title"), count: deployments.count)
            }
        }
    }
}

// MARK: - The detail

struct DeploymentDetailView: View {
    let id: String

    @Environment(\.paneContext) private var paneContext
    @Environment(DevStore.self) private var store
    @Environment(HubCapabilities.self) private var capabilities
    @Environment(ToastCenter.self) private var toasts
    @Environment(Router.self) private var router
    @Environment(\.openURL) private var openURL
    @State private var review: DeploymentReviewDraft?

    private var actions: DevActions { DevActions(store: store, toasts: toasts, router: router, openURL: openURL) }
    private var isOffline: Bool { store.deployments.error?.isConnectivity == true }

    var body: some View {
        Group {
            if !capabilities.reviewsDeployments {
                EmptyState(ErrorCopy.message(for: .notFound), symbol: "questionmark.folder", placement: .center)
            } else if let deployment = store.deployment(id) {
                content(deployment, canAct: store.deployments.value?.canAct == true)
            } else {
                missing
            }
        }
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .task(id: id) {
            if capabilities.reviewsDeployments { await store.loadDeployments() }
        }
        .sheet(item: $review) { draft in
            DeploymentReviewSheet(draft: draft)
        }
    }

    @ViewBuilder private var missing: some View {
        switch store.deployments {
        case .empty:
            VStack(alignment: .leading, spacing: Spacing.m) {
                ForEach(0..<4, id: \.self) { SkeletonRow(seed: $0) }
            }
            .padding(Spacing.screenMargin)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        case .failed(let error, nil):
            EmptyState(
                ErrorCopy.message(for: DevErrors.errorCase(error, dataFrom: nil)), symbol: "exclamationmark.triangle", placement: .center,
                actionTitle: CommonCopy.retry, actionSymbol: "arrow.clockwise", action: { Task { await store.loadDeployments() } })
        default:
            EmptyState(
                DevCopy.string("dev.deployment.gone"), symbol: "checkmark.circle", placement: .center,
                actionTitle: CommonCopy.retry, actionSymbol: "arrow.clockwise", action: { Task { await store.loadDeployments() } })
        }
    }

    private func content(_ deployment: Deployment, canAct: Bool) -> some View {
        DetailColumn {
            DetailHeader(title: deployment.title, subtitle: deployment.repoPath) {
                HostCapsule(host: .github)
            }
            StateCard(status: deployment.canApprove ? .attention : .waiting, sentence: sentence(deployment)) {
                if let created = deployment.created {
                    StateLine(symbol: "clock", text: DevCopy.string("dev.deployment.started \(RelativeAge().ago(created))"))
                }
                if deployment.canApprove && !canAct {
                    StateLine(symbol: "lock", text: DevCopy.string("dev.deployment.actions_off"))
                } else if deployment.canApprove && isOffline {
                    StateLine(symbol: "wifi.slash", text: CommonCopy.unavailableOffline)
                }
            }
            environments(deployment)
            facts(deployment)
            Label(DevCopy.string("dev.deployment.github_only"), systemImage: "building.2")
                .font(.footnote)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, Spacing.xs)
        }
        .navigationTitle(deployment.title)
        .toolbar { toolbar(deployment, mayReview: deployment.canApprove && canAct && !isOffline) }
        .refreshable { await store.loadDeployments() }
    }

    private func sentence(_ deployment: Deployment) -> String {
        if deployment.canApprove { return DevCopy.string("dev.deployment.sentence.yours") }
        let names = deployment.reviewers
        return names.isEmpty
            ? DevCopy.string("dev.deployment.sentence.someone")
            : DevCopy.string("dev.deployment.sentence.others \(names.joined(separator: ", "))")
    }

    private func environments(_ deployment: Deployment) -> some View {
        DetailSection(DevCopy.string("dev.deployment.environments"), count: deployment.environments.count) {
            CardRows(items: deployment.environments) { environment in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                    StatusGlyph(environment.canApprove ? .attention : .waiting)
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        Text(verbatim: environment.name)
                            .font(.subheadline.weight(.semibold))
                        Text(environmentLine(environment))
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: 0)
                }
                .accessibilityElement(children: .combine)
            }
        }
    }

    /// "Tu peux le relire · minuterie de 5 min", or who may.
    private func environmentLine(_ environment: DeploymentEnvironment) -> String {
        var line =
            if environment.canApprove {
                DevCopy.string("dev.deployment.you_may_review")
            } else if environment.reviewers.isEmpty {
                DevCopy.string("dev.deployment.no_reviewers")
            } else {
                DevCopy.string("dev.deployment.reviewers \(environment.reviewers.joined(separator: ", "))")
            }
        if environment.waitTimer > 0 {
            line += " · " + DevCopy.string("dev.deployment.wait_timer \(environment.waitTimer)")
        }
        return line
    }

    private func facts(_ deployment: Deployment) -> some View {
        DetailSection(DevCopy.string("dev.detail.infos")) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                InfoRow(label: DevCopy.string("dev.info.pipeline"), value: deployment.workflow)
                if let branch = deployment.branch {
                    InfoRow(label: DevCopy.string("dev.info.branch"), value: branch, monospaced: true)
                }
                InfoRow(
                    label: DevCopy.string("dev.info.commit"),
                    value: deployment.commit.isEmpty ? deployment.shortHead : "\(deployment.shortHead) · \(deployment.commit)")
                if let event = deployment.event {
                    InfoRow(label: DevCopy.string("dev.info.trigger"), value: event)
                }
                if let actor = deployment.actor {
                    InfoRow(label: DevCopy.string("dev.deployment.actor"), value: actor)
                }
            }
            .padding(Spacing.cardPadding)
        }
    }

    @ToolbarContentBuilder
    private func toolbar(_ deployment: Deployment, mayReview: Bool) -> some ToolbarContent {
        ToolbarItem(placement: barPlacement) {
            if mayReview {
                DevBarButton(DevCopy.string("dev.deployment.approve"), systemImage: "checkmark.seal") {
                    review = DeploymentReviewDraft(deployment: deployment, state: .approved)
                }
                .devProminent()
            } else {
                DevBarButton(DevCopy.string("dev.action.open"), systemImage: "safari") { actions.open(URL(string: deployment.url)) }
            }
        }
        ToolbarItem(placement: barPlacement) {
            Menu {
                if mayReview {
                    Button(DevCopy.string("dev.deployment.reject"), systemImage: "xmark.octagon", role: .destructive) {
                        review = DeploymentReviewDraft(deployment: deployment, state: .rejected)
                    }
                    Divider()
                }
                Button(DevCopy.string("dev.action.open_browser"), systemImage: "safari") { actions.open(URL(string: deployment.url)) }
                Button(DevCopy.string("dev.action.copy_link"), systemImage: "link") {
                    actions.copy(deployment.url, toast: DevCopy.string("dev.toast.link_copied"))
                }
            } label: {
                Label(CommonCopy.more, systemImage: "ellipsis")
            }
        }
    }

    private var barPlacement: ToolbarItemPlacement {
        #if os(iOS)
        DevBar.placement(besideList: paneContext.isDetailPane)
        #else
        .primaryAction
        #endif
    }
}

// MARK: - The review sheet

/// What a review sheet sends: the deployment as shown, and approve or reject.
struct DeploymentReviewDraft: Identifiable {
    let id = UUID()
    let deployment: Deployment
    let state: DeploymentReviewRequest.State
}

/// "Approuver le déploiement" or "Refuser le déploiement": what goes where at which commit, an
/// optional comment, and the button. The sheet is the confirmation. One key per text, so a
/// double tap sends once; a refusal is said inline and the list is read again.
struct DeploymentReviewSheet: View {
    let draft: DeploymentReviewDraft

    @Environment(DevStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @Environment(\.dismiss) private var dismiss
    @State private var comment = ""
    @State private var key = Self.newKey()
    /// The head sent; a push in between moves it to the one read again, for another try.
    @State private var head: String?
    @State private var isSending = false
    @State private var sendError: String?
    /// It no longer waits, or the user may not review it: nothing more to send from here.
    @State private var isClosed = false
    @State private var confirmsDiscard = false
    @State private var isClosing = false

    private var deployment: Deployment { draft.deployment }
    private var approves: Bool { draft.state == .approved }
    private var currentHead: String { head ?? deployment.head }
    private var targets: String { DeploymentCopy.environments(deployment.reviewable) }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Label(question, systemImage: approves ? "checkmark.seal" : "xmark.octagon")
                        .font(.subheadline)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Section {
                    TextField(DevCopy.string("dev.deployment.comment"), text: binding, axis: .vertical)
                        .lineLimit(3...8)
                } footer: {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        if let sendError {
                            Text(sendError).foregroundStyle(Color.hub.statusAttentionText)
                        }
                        Text(DevCopy.string("dev.deployment.footnote"))
                    }
                }
            }
            .formStyle(.grouped)
            .navigationTitle(approves ? DevCopy.string("dev.deployment.approve.title") : DevCopy.string("dev.deployment.reject.title"))
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.cancel, systemImage: "xmark") {
                        if comment.isEmpty { close() } else { confirmsDiscard = true }
                    }
                    .devSheetButton()
                }
                ToolbarItem(placement: .confirmationAction) {
                    confirmButton
                        .devSheetButton()
                        .disabled(!canSend)
                }
            }
        }
        .interactiveDismissDisabled(!comment.isEmpty && !isClosing)
        .confirmationDialog(CommonCopy.discardTitle, isPresented: $confirmsDiscard, titleVisibility: .visible) {
            Button(CommonCopy.discardConfirm, role: .destructive) { close() }
            Button(CommonCopy.discardKeep, role: .cancel) {}
        }
        .sensoryFeedback(.error, trigger: sendError) { _, new in new != nil }
        .presentationDetents([.medium, .large])
        #if os(macOS)
        .frame(minWidth: DevMetrics.sheetWidth, minHeight: DevMetrics.sheetHeight)
        #endif
    }

    @ViewBuilder private var confirmButton: some View {
        if approves {
            Button(DevCopy.string("dev.deployment.approve"), systemImage: "checkmark.seal.fill") { send() }
                .devProminent()
        } else {
            Button(DevCopy.string("dev.deployment.reject"), systemImage: "xmark.octagon.fill", role: .destructive) { send() }
                .tint(Color.hub.statusAttention)
        }
    }

    /// "Approuver widgets · deploy vers production, au commit 3f9c012 ?"
    private var question: String {
        let what = "\(deployment.repo) · \(deployment.workflow.isEmpty ? deployment.title : deployment.workflow)"
        let head = String(currentHead.prefix(7))
        return approves
            ? DevCopy.string("dev.deployment.question.approve \(what) \(targets) \(head)")
            : DevCopy.string("dev.deployment.question.reject \(what) \(targets) \(head)")
    }

    private var binding: Binding<String> {
        Binding {
            comment
        } set: { value in
            guard value != comment else { return }
            comment = DeploymentReviewRequest.clip(value)
            sendError = nil
            // Another comment is another review: the hub must not take it for the one before.
            key = Self.newKey()
        }
    }

    private var canSend: Bool {
        !isSending && !isClosed && !currentHead.isEmpty && !deployment.reviewable.isEmpty
    }

    static func newKey() -> String { UUID().uuidString.lowercased() }

    private func send() {
        guard canSend else { return }
        isSending = true
        sendError = nil
        let request = DeploymentReviewRequest(
            head: currentHead, state: draft.state, comment: comment.trimmingCharacters(in: .whitespacesAndNewlines),
            environments: deployment.reviewable.map(\.id))
        Task {
            defer { isSending = false }
            do throws(APIError) {
                try await store.review(deployment: deployment.id, request, key: key)
                let done = approves
                    ? DevCopy.string("dev.deployment.approved \(targets)") : DevCopy.string("dev.deployment.rejected \(targets)")
                toasts.show(ToastItem(done, symbol: approves ? "checkmark.seal.fill" : "xmark.octagon.fill", symbolColor: .hub.statusOk))
                close()
            } catch {
                failed(error)
            }
        }
    }

    private func failed(_ error: APIError) {
        switch error {
        case .server(409, "head_moved"?, _):
            sendError = DevCopy.string("dev.deployment.head_moved")
            if let fresh = store.deployment(deployment.id)?.head, !fresh.isEmpty, fresh != currentHead {
                head = fresh
                key = Self.newKey()
            }
        case .server(409, "not_waiting"?, _), .notFound:
            sendError = DevCopy.string("dev.deployment.gone")
            isClosed = true
        case .server(409, "not_reviewer"?, let detail):
            let reviewers = store.deployment(deployment.id)?.reviewers ?? deployment.reviewers
            sendError =
                reviewers.isEmpty
                ? DevCopy.string("dev.deployment.not_reviewer")
                : DevCopy.string("dev.deployment.not_reviewer.named \(reviewers.joined(separator: ", "))")
            if reviewers.isEmpty, let detail, !detail.isEmpty { sendError? += " " + detail }
            isClosed = true
        case .disabled:
            sendError = DevCopy.string("dev.deployment.actions_off")
            isClosed = true
        case .offline, .timedOut, .transport:
            sendError = CommonCopy.unavailableOffline
        case .server, .cancelled, .decoding, .encoding, .notPaired:
            sendError = CommonCopy.sendFailed
        default:
            sendError = ErrorCopy.message(for: DevErrors.errorCase(error, dataFrom: nil))
        }
    }

    private func close() {
        isClosing = true
        Task { @MainActor in dismiss() }
    }
}
