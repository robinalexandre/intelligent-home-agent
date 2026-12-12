import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Pipelines (DESIGN §6.4): the deployments waiting for a review first, then the runs grouped
/// by repo, running rows live, stale rows "as last seen".
struct PipelineListView: View {
    @Environment(DevStore.self) private var store
    @Environment(HubCapabilities.self) private var capabilities
    @Environment(ToastCenter.self) private var toasts
    @Environment(Router.self) private var router
    @Environment(\.openURL) private var openURL
    @State private var rerun: Build?

    private var actions: DevActions { DevActions(store: store, toasts: toasts, router: router, openURL: openURL) }

    private var waiting: [Deployment] {
        capabilities.reviewsDeployments ? store.deployments.value?.deployments ?? [] : []
    }

    var body: some View {
        let waiting = self.waiting
        DevListScreen(
            title: DevCopy.string("dev.title.pipelines"),
            hosts: { $0.hosts(of: $0.builds.map(\.host)) },
            isEmpty: { $0.builds.isEmpty && waiting.isEmpty },
            empty: EmptyState(DevCopy.string("dev.empty.pipelines"), symbol: "bolt.horizontal"),
            keyActions: keyActions
        ) { activity in
            let actions = self.actions
            WaitingDeploymentsSection(deployments: waiting)
            ForEach(RepoGroup.group(activity.builds, by: \.repo)) { group in
                Section {
                    ForEach(group.items) { run in
                        DevRowLink(route: .dev(.run(id: run.id))) {
                            RunRow(run: run, isPending: store.pending.contains(run.id))
                        }
                        .itemActions(
                            leading: RunActions.leading(run, actions),
                            trailing: RunActions.trailing(run, actions) { rerun = run })
                    }
                } header: {
                    RepoSubheader(group.repo)
                }
            }
        }
        .confirmationDialog(
            rerun.map { DevCopy.string("dev.confirm.rerun_run \($0.runTitle)") } ?? "",
            isPresented: Binding { rerun != nil } set: { if !$0 { rerun = nil } }, titleVisibility: .visible,
            presenting: rerun
        ) { run in
            Button(DevCopy.string("dev.action.rerun")) {
                let actions = DevActions(store: store, toasts: toasts, router: router, openURL: openURL)
                Task {
                    _ = await actions.host(DevCopy.string("dev.toast.rerun \(run.runTitle)"), symbol: "arrow.clockwise") {
                        () async throws(APIError) in try await store.rerun(run: run.id)
                    }
                }
            }
            Button(CommonCopy.cancel, role: .cancel) {}
        }
        .task(id: capabilities.reviewsDeployments) {
            if capabilities.reviewsDeployments { await store.loadDeployments() }
        }
    }

    private func keyActions(_ route: Route) -> [ItemAction] {
        guard case .dev(.run(let id)) = route, let run = store.run(id) else { return [] }
        return RunActions.leading(run, actions) + RunActions.trailing(run, actions) { rerun = run }
    }
}

/// Run detail (DESIGN §6.4): status, pipeline, branch, trigger, commit, duration, who asked,
/// then the steps by job; failed steps unfold their error lines.
struct RunDetailView: View {
    @Environment(\.paneContext) private var paneContext
    let id: String

    @Environment(DevStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @Environment(Router.self) private var router
    @Environment(\.openURL) private var openURL
    @State private var confirmsRerun = false
    @State private var unfolded: Set<String> = []
    @State private var isWorking = false

    private var actions: DevActions { DevActions(store: store, toasts: toasts, router: router, openURL: openURL) }
    private var isOffline: Bool { store.state.error?.isConnectivity == true }

    var body: some View {
        Group {
            if let run = store.run(id) {
                content(run)
            } else {
                DevMissingItem(route: .dev(.run(id: id))) { [id] store in
                    if store.run(id) == nil { await store.loadRun(id) }
                    return store.run(id) != nil
                }
            }
        }
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .task(id: id) {
            await store.loadRun(id)
            while !Task.isCancelled, store.runStepsMove(id) {
                try? await Task.sleep(for: DevStore.liveRunPoll)
                guard !Task.isCancelled else { return }
                await store.loadRun(id)
            }
        }
    }

    private func content(_ run: Build) -> some View {
        DetailColumn {
            DetailHeader(title: run.pipeline, titleLanguage: nil, subtitle: "\(run.repo) · \(run.number)") {
                HostCapsule(host: run.host)
                Chip(DevCopy.trigger(run.trigger), symbol: run.trigger == .manual ? "hand.tap" : "arrow.up.circle", tone: .neutral, size: .small)
                if store.pending.contains(run.id) {
                    Chip(CommonCopy.pendingSend, symbol: "arrow.triangle.2.circlepath", tone: .status(.running), size: .small)
                }
            }
            TimelineView(.periodic(from: .now, by: run.status == .running ? 1 : 60)) { timeline in
                StateCard(status: run.devStatus, sentence: sentence(run, now: timeline.date), asLastSeen: run.stale) {
                    if run.status == .running { IndeterminateBar() }
                    if isOffline && run.host == .github && !run.status.isRunning {
                        StateLine(symbol: "wifi.slash", text: DevCopy.string("dev.run.rerun_offline"))
                    }
                    if run.stale, let seen = run.ended ?? run.started {
                        StateLine(symbol: "clock.arrow.circlepath", text: DevCopy.string("dev.run.last_seen \(RelativeAge().clock(seen))"))
                    }
                    if let ack = run.ack {
                        StateLine(
                            symbol: "bell.slash.fill", text: ackSentence(ack),
                            actionTitle: DevCopy.string("dev.action.reactivate")
                        ) {
                            actions.undoable(DevCopy.string("dev.toast.run_reactivated \(run.runTitle)"), symbol: "bell.fill") {
                                store.unacknowledge(run: run.id)
                            }
                        }
                    }
                }
            }
            facts(run)
            steps(run)
            if run.host.isWork {
                Label(DevCopy.string("dev.work.run_host_only"), systemImage: "building.2")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, Spacing.xs)
            }
        }
        .navigationTitle(run.runTitle)
        .toolbar { toolbar(run) }
        .confirmationDialog(DevCopy.string("dev.confirm.rerun_run \(run.runTitle)"), isPresented: $confirmsRerun, titleVisibility: .visible) {
            Button(DevCopy.string("dev.action.rerun")) { rerun(run) }
            Button(CommonCopy.cancel, role: .cancel) {}
        }
        .sensoryFeedback(.warning, trigger: confirmsRerun) { _, new in new }
        .refreshable { await store.loadRun(run.id) }
        .menuBarActions(\.itemActions, itemActions(run))
    }

    private func itemActions(_ run: Build) -> ItemActions {
        let actions = actions
        var result = ItemActions()
        if run.status == .failed && run.ack == nil {
            result.acknowledge = { acknowledge(run) }
        }
        result.openInBrowser = { actions.open(run.devURL) }
        result.copyLink = { actions.copy(run.url, toast: DevCopy.string("dev.toast.link_copied")) }
        return result
    }

    private func sentence(_ run: Build, now: Date) -> String {
        let word = DevCopy.run(run.status)
        let capitalized = word.prefix(1).uppercased() + word.dropFirst()
        if run.status == .running, let duration = run.runDuration(now: now) {
            return DevCopy.string("dev.run.sentence.running \(duration)")
        }
        return capitalized + "."
    }

    private func ackSentence(_ ack: Ack) -> String {
        var text: String
        if let day = ack.untilDay, let date = day.start(in: .current) {
            text = DevCopy.string("dev.state.run_acked_until \(RelativeAge().shortDate(date, now: .now))")
        } else {
            text = DevCopy.string("dev.state.run_acked")
        }
        if !ack.note.isEmpty { text += " · " + ack.note }
        return text
    }

    private func facts(_ run: Build) -> some View {
        let ages = RelativeAge()
        return DetailSection(DevCopy.string("dev.detail.infos")) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                InfoRow(label: DevCopy.string("dev.info.pipeline"), value: run.pipeline)
                InfoRow(label: DevCopy.string("dev.info.branch"), value: run.branch, monospaced: true)
                InfoRow(label: DevCopy.string("dev.info.trigger"), value: DevCopy.trigger(run.trigger))
                if !run.commit.isEmpty { InfoRow(label: DevCopy.string("dev.info.commit"), value: run.commit) }
                if let duration = run.runDuration() { InfoRow(label: DevCopy.string("dev.info.duration"), value: duration) }
                if let started = run.started { InfoRow(label: DevCopy.string("dev.info.started"), value: ages.ago(started)) }
                if !run.requestedBy.isEmpty { InfoRow(label: DevCopy.string("dev.info.requested_by"), value: run.requestedBy) }
            }
            .padding(Spacing.cardPadding)
        }
    }

    @ViewBuilder
    private func steps(_ run: Build) -> some View {
        let detail = store.runDetails[run.id]
        DetailSection(DevCopy.string("dev.detail.steps")) {
            switch detail {
            case .some(.cached(let value, _)), .some(.fresh(let value, _)):
                stepList(value)
            case .some(.failed(_, let value?)):
                stepList(value)
            case .some(.failed(let error, nil)):
                Text(ErrorCopy.message(for: DevErrors.errorCase(error, dataFrom: nil)))
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .padding(Spacing.cardPadding)
            case .some(.empty), .none:
                VStack(spacing: 0) {
                    ForEach(0..<3, id: \.self) { SkeletonRow(seed: $0, density: .compact) }
                }
                .padding(.horizontal, Spacing.cardPadding)
            }
        }
    }

    /// A GitHub run's steps show as soon as it starts; an Azure DevOps one's once it ended.
    private func emptySteps(_ detail: BuildDetail) -> String {
        guard detail.build.status.isRunning else { return DevCopy.string("dev.steps.unavailable") }
        return DevCopy.string(detail.build.host == .github ? "dev.steps.starting" : "dev.steps.running")
    }

    @ViewBuilder
    private func stepList(_ detail: BuildDetail) -> some View {
        if !detail.stepsAvailable || detail.steps.isEmpty {
            Text(emptySteps(detail))
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
                .padding(Spacing.cardPadding)
        } else {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(detail.jobs.enumerated()), id: \.offset) { index, job in
                    if index > 0 { Divider() }
                    Text(job.job)
                        .font(.hub.ref(.caption, weight: .semibold))
                        .foregroundStyle(.secondary)
                        .padding(.horizontal, Spacing.cardPadding)
                        .padding(.top, Spacing.m)
                        .padding(.bottom, Spacing.xs)
                    ForEach(job.steps) { step in
                        PipelineStepRow(step: step, isUnfolded: Binding {
                            unfolded.contains(step.id) || (step.state == .failed && !unfolded.contains("-\(step.id)"))
                        } set: { open in
                            if step.state == .failed {
                                if open { unfolded.remove("-\(step.id)") } else { unfolded.insert("-\(step.id)") }
                            } else {
                                if open { unfolded.insert(step.id) } else { unfolded.remove(step.id) }
                            }
                        })
                        .padding(.horizontal, Spacing.cardPadding)
                        .padding(.vertical, Spacing.s)
                    }
                }
            }
            .padding(.bottom, Spacing.s)
        }
    }

    @ToolbarContentBuilder
    private func toolbar(_ run: Build) -> some ToolbarContent {
        ToolbarItem(placement: barPlacement) {
            if run.host == .github && !run.status.isRunning {
                DevBarButton(DevCopy.string("dev.action.rerun"), systemImage: "arrow.clockwise") { confirmsRerun = true }
                    .disabled(isOffline || isWorking)
                    .devProminent()
            } else {
                DevBarButton(run.host.isWork ? DevCopy.string("dev.action.open_ado") : DevCopy.string("dev.action.open"), systemImage: "safari") {
                    actions.open(run.devURL)
                }
            }
        }
        ToolbarItem(placement: barPlacement) {
            Menu {
                if run.status == .failed && run.ack == nil {
                    Button(DevCopy.string("dev.action.ack"), systemImage: "bell.slash") { acknowledge(run) }
                    Button(DevCopy.string("dev.action.ack_run_note"), systemImage: "bell.badge.slash") {
                        router.open(.dev(.ackRun(id: run.id)))
                    }
                }
                if run.ack != nil {
                    Button(DevCopy.string("dev.action.reactivate"), systemImage: "bell") {
                        actions.undoable(DevCopy.string("dev.toast.run_reactivated \(run.runTitle)"), symbol: "bell.fill") {
                            store.unacknowledge(run: run.id)
                        }
                    }
                }
                Button(DevCopy.string("dev.action.diagnose"), systemImage: "sparkles") {
                    router.open(.dev(.delegate(.init(kind: .build, id: run.id), mode: .diagnose)))
                }
                if HubCapabilities.sendingToSessions, let request = SessionMessageDraftRequest.suggested(for: run) {
                    Button(DevCopy.string("dev.action.send_to_session"), systemImage: "paperplane") {
                        router.open(.dev(.sendToSession(request)))
                    }
                }
                Divider()
                Button(run.host.isWork ? DevCopy.string("dev.action.open_ado") : DevCopy.string("dev.action.open_browser"), systemImage: "safari") {
                    actions.open(run.devURL)
                }
                Button(DevCopy.string("dev.action.copy_link"), systemImage: "link") {
                    actions.copy(run.url, toast: DevCopy.string("dev.toast.link_copied"))
                }
            } label: {
                Label(CommonCopy.more, systemImage: "ellipsis")
            }
        }
    }

    private func acknowledge(_ run: Build) {
        actions.undoable(DevCopy.string("dev.toast.run_acked \(run.runTitle)"), symbol: "bell.slash.fill") {
            store.acknowledge(run: run.id, note: nil)
        }
    }

    private func rerun(_ run: Build) {
        isWorking = true
        Task {
            defer { isWorking = false }
            _ = await actions.host(DevCopy.string("dev.toast.rerun \(run.runTitle)"), symbol: "arrow.clockwise") {
                () async throws(APIError) in try await store.rerun(run: run.id)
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

/// One step of a run: its mark, name and state; a failed step shows its error lines.
struct PipelineStepRow: View {
    let step: BuildStep
    @Binding var isUnfolded: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            if step.errors.isEmpty {
                line.accessibilityElement(children: .combine)
            } else {
                Button {
                    withAnimation(HubMotion.adapted(HubMotion.spring, reduceMotion: reduceMotion)) { isUnfolded.toggle() }
                } label: {
                    line.hubTouchTarget(width: false)
                }
                .buttonStyle(.plain)
                .accessibilityElement(children: .combine)
            }
            if isUnfolded && !step.errors.isEmpty {
                failedLines
            }
        }
    }

    private var line: some View {
        HStack(spacing: Spacing.m) {
            Image(systemName: Self.symbol(step.state))
                .symbolRenderingMode(.monochrome)
                .font(.body.weight(.semibold))
                .foregroundStyle(Self.color(step.state))
                .frame(width: HubSize.statusGlyph)
                .accessibilityHidden(true)
            Text(step.name)
                .font(.hub.ref(.subheadline))
                .foregroundStyle(.primary)
            Spacer(minLength: Spacing.s)
            Text(DevCopy.step(step.state))
                .font(.footnote)
                .foregroundStyle(step.state == .failed ? Color.hub.statusAttentionText : .secondary)
            if !step.errors.isEmpty {
                Image(systemName: "chevron.down")
                    .font(.caption.weight(.bold))
                    .foregroundStyle(.secondary)
                    .rotationEffect(.degrees(isUnfolded ? 180 : 0))
            }
        }
        .contentShape(.rect)
    }

    private var failedLines: some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            Text(DevCopy.string("dev.steps.failed_lines"))
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.secondary)
            ForEach(Array(step.errors.enumerated()), id: \.offset) { _, line in
                Text(verbatim: line)
                    .font(.hub.ref(.footnote))
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(Spacing.m)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.fill.quaternary, in: .rect(cornerRadius: Radius.thumbnail, style: .continuous))
        .padding(.leading, HubSize.statusGlyph + Spacing.m)
        .transition(HubMotion.slide(edge: .top, reduceMotion: reduceMotion))
    }

    static func symbol(_ state: StepState) -> String {
        switch state {
        case .succeeded: "checkmark.circle.fill"
        case .issues: "exclamationmark.triangle.fill"
        case .failed: "xmark.circle.fill"
        case .canceled: "slash.circle"
        case .skipped: "minus.circle"
        case .running: "arrow.triangle.2.circlepath"
        case .queued: "circle.dotted"
        case .unknown: "questionmark.circle"
        }
    }

    static func color(_ state: StepState) -> Color {
        switch state {
        case .succeeded: .hub.statusOk
        case .issues, .running: .hub.statusPendingText
        case .failed: .hub.statusAttention
        case .canceled, .skipped, .queued, .unknown: .secondary
        }
    }
}
