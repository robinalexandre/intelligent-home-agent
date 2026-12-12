import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI

/// A PR's CI check (DESIGN §6.3): its state, then, for a GitHub Actions job of the PR's repo,
/// the steps and the failed step's log lines the hub reads on GitHub (docs/hub-api.md §7.1).
/// Any other check (Azure DevOps, a commit status, another app's) links to its host.
struct CheckDetailView: View {
    let pullRequest: String
    let check: String

    @Environment(DevStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @Environment(Router.self) private var router
    @Environment(\.openURL) private var openURL

    private var actions: DevActions { DevActions(store: store, toasts: toasts, router: router, openURL: openURL) }

    var body: some View {
        Group {
            if let pr = store.pullRequest(pullRequest), let item = pr.checks.first(where: { $0.name == check }) {
                content(pr, item)
            } else {
                DevMissingItem(route: .dev(.checkSteps(pullRequest: pullRequest, check: check))) { [pullRequest, check] store in
                    store.pullRequest(pullRequest)?.checks.contains { $0.name == check } == true
                }
            }
        }
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
    }

    private func content(_ pr: PullRequest, _ item: Check) -> some View {
        let reads = pr.readsJob(of: item)
        let loaded = reads ? store.checkJob(pr: pr.id, check: item.name) : .empty
        let job = loaded.value
        return DetailColumn {
            DetailHeader(title: item.name, titleLanguage: nil, subtitle: pr.ref) {
                HostCapsule(host: pr.host)
                Chip(
                    item.required ? DevCopy.string("dev.check.required") : DevCopy.string("dev.check.optional"),
                    tone: .neutral, size: .small)
            }
            StateCard(status: Self.status(item, job?.job), sentence: Self.sentence(item, job)) {
                if let completed = job?.job.completed {
                    StateLine(symbol: "clock", text: DevCopy.string("dev.check.ended \(RelativeAge().ago(completed))"))
                }
                if reads, job != nil, loaded.error?.isConnectivity == true {
                    StateLine(symbol: "wifi.slash", text: DevCopy.string("dev.check.offline_cached"))
                }
            }
            if reads {
                jobSections(pr, item, loaded)
            } else {
                hostOnly(pr, item)
            }
            HStack(spacing: Spacing.m) {
                openButton(pr, link: job?.job.url ?? item.link)
                sendButton(pr, item)
            }
        }
        .navigationTitle(item.name)
        .refreshable {
            if reads { await store.loadCheckJob(pr: pr.id, check: item.name) }
        }
        .task(id: LoadKey(pr: pr.id, check: item.name, state: item.state)) {
            if reads { await store.loadCheckJob(pr: pr.id, check: item.name) }
        }
        .menuBarActions(\.itemActions, itemActions(link: job?.job.url ?? item.link))
    }

    /// The check is read again when the PR shows it in another state (after a rerun).
    private struct LoadKey: Hashable {
        let pr: String
        let check: String
        let state: CheckState
    }

    // MARK: Steps and log

    @ViewBuilder
    private func jobSections(_ pr: PullRequest, _ item: Check, _ loaded: Loadable<CheckJob>) -> some View {
        switch loaded {
        case .cached(let job, _), .fresh(let job, _), .failed(_, let job?):
            steps(job)
            log(job)
        case .failed(let error, nil):
            if case .server(_, "not_github"?, _) = error {
                hostOnly(pr, item)
            } else {
                DetailSection(DevCopy.string("dev.detail.steps")) {
                    failure(error, pr: pr, item: item)
                }
            }
        case .empty:
            DetailSection(DevCopy.string("dev.detail.steps")) {
                VStack(spacing: 0) {
                    ForEach(0..<4, id: \.self) { SkeletonRow(seed: $0, density: .compact) }
                }
                .padding(.horizontal, Spacing.cardPadding)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(DevCopy.string("dev.check.loading"))
            }
        }
    }

    private func failure(_ error: APIError, pr: PullRequest, item: Check) -> some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            Label {
                Text(
                    error.isConnectivity
                        ? DevCopy.string("dev.check.offline")
                        : ErrorCopy.message(for: DevErrors.errorCase(error, dataFrom: nil))
                )
                .fixedSize(horizontal: false, vertical: true)
            } icon: {
                Image(systemName: error.isConnectivity ? "wifi.slash" : "exclamationmark.triangle")
            }
            .font(.subheadline)
            .foregroundStyle(.secondary)
            Button(CommonCopy.retry, systemImage: "arrow.clockwise") {
                Task { await store.loadCheckJob(pr: pr.id, check: item.name) }
            }
            .font(.subheadline.weight(.semibold))
            .buttonStyle(.bordered)
            .buttonBorderShape(.capsule)
            .tint(Color.hub.tint)
        }
        .padding(Spacing.cardPadding)
    }

    @ViewBuilder
    private func steps(_ job: CheckJob) -> some View {
        DetailSection(DevCopy.string("dev.detail.steps"), count: job.steps.isEmpty ? nil : job.steps.count) {
            if job.steps.isEmpty {
                Text(job.job.state.isRunning ? DevCopy.string("dev.check.steps_coming") : DevCopy.string("dev.check.no_steps"))
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(Spacing.cardPadding)
            } else {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(job.steps.enumerated()), id: \.element.id) { index, step in
                        if index > 0 {
                            Divider().padding(.leading, Spacing.cardPadding + HubSize.statusGlyph + Spacing.m)
                        }
                        JobStepRow(step: step, isFailed: step.number == job.failedStep)
                    }
                }
                .clipShape(.rect(cornerRadius: Radius.card, style: .continuous))
            }
        }
    }

    @ViewBuilder
    private func log(_ job: CheckJob) -> some View {
        if let log = job.log, !log.text.isEmpty {
            DetailSection(title: DevCopy.string("dev.check.log"), accessory: {
                Button(DevCopy.string("dev.check.copy_log"), systemImage: "doc.on.doc") {
                    actions.copy(log.text, toast: DevCopy.string("dev.toast.log_copied"))
                }
                .font(.footnote.weight(.semibold))
                .buttonStyle(.borderless)
                .tint(Color.hub.tint)
                .hubTouchTarget(width: false)
            }) {
                LogExcerpt(log: log, stepName: job.steps.first { $0.number == log.step }?.name)
            }
        } else if job.logError != nil {
            DetailSection(DevCopy.string("dev.check.log")) {
                Text(DevCopy.string("dev.check.log_unavailable"))
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(Spacing.cardPadding)
            }
        }
    }

    // MARK: Checks the hub does not read

    @ViewBuilder
    private func hostOnly(_ pr: PullRequest, _ item: Check) -> some View {
        let lines = pr.changes.filter { $0.kind == .check && $0.text.hasPrefix(item.name) }.map { ChangeLine.machineLine($0.text) }
        if !lines.isEmpty {
            DetailSection(DevCopy.string("dev.detail.news"), count: lines.count) {
                VStack(alignment: .leading, spacing: Spacing.m) {
                    ForEach(lines, id: \.self) { line in
                        Text(verbatim: line).font(.hub.ref(.footnote)).textSelection(.enabled)
                    }
                }
                .padding(Spacing.cardPadding)
            }
        }
        Label(
            pr.host.isWork ? DevCopy.string("dev.check.work_host_only") : DevCopy.string("dev.check.not_actions"),
            systemImage: pr.host.isWork ? "building.2" : "info.circle"
        )
        .font(.footnote)
        .foregroundStyle(.secondary)
        .fixedSize(horizontal: false, vertical: true)
        .padding(.horizontal, Spacing.xs)
    }

    @ViewBuilder
    private func openButton(_ pr: PullRequest, link: String?) -> some View {
        if let url = link.flatMap(URL.init(string:)), url.scheme?.lowercased() == "https" {
            let title =
                pr.host.isWork
                ? DevCopy.string("dev.action.open_ado")
                : url.host() == "github.com" ? DevCopy.string("dev.action.open_github") : DevCopy.string("dev.action.open")
            Button(title, systemImage: "arrow.up.forward.square") { actions.open(url) }
                .font(.subheadline.weight(.semibold))
                .buttonStyle(.bordered)
                .buttonBorderShape(.capsule)
                .tint(Color.hub.tint)
        }
    }

    /// "Envoyer à la session": this failed check, its job and log tail, to the PR's session.
    @ViewBuilder
    private func sendButton(_ pr: PullRequest, _ item: Check) -> some View {
        if HubCapabilities.sendingToSessions, !pr.status.isFinal, item.state == .failed || item.state == .broken {
            Button(DevCopy.string("dev.action.send_to_session"), systemImage: "paperplane") {
                router.open(.dev(.sendToSession(.failedCheck(item.name, pr: pr.id))))
            }
            .font(.subheadline.weight(.semibold))
            .buttonStyle(.borderedProminent)
            .buttonBorderShape(.capsule)
            .tint(Color.hub.tint)
        }
    }

    private func itemActions(link: String?) -> ItemActions {
        let actions = actions
        var result = ItemActions()
        guard let link, let url = URL(string: link) else { return result }
        result.openInBrowser = { actions.open(url) }
        result.copyLink = { actions.copy(link, toast: DevCopy.string("dev.toast.link_copied")) }
        return result
    }

    // MARK: Words

    private static func status(_ item: Check, _ job: ActionsJob?) -> ItemStatus {
        switch job?.state {
        case .passed?: return .ready
        case .failed?: return .attention
        case .running?, .queued?: return .running
        case .canceled?, .skipped?: return .quiet
        case .unknown?, nil: break
        }
        switch item.state {
        case .passed: return .ready
        case .running, .queued: return .running
        case .skipped, .unknown: return .quiet
        case .failed, .broken, .expired: return .attention
        }
    }

    private static func sentence(_ item: Check, _ job: CheckJob?) -> String {
        if let job {
            switch job.job.state {
            case .failed:
                if let step = job.steps.first(where: { $0.number == job.failedStep }) {
                    return DevCopy.string("dev.check.sentence.failed_at \(step.name)")
                }
            case .passed:
                if let duration = job.job.duration {
                    return DevCopy.string("dev.check.sentence.passed_in \(Formatters.duration(Int(duration)))")
                }
            case .running, .queued:
                return DevCopy.string("dev.check.sentence.running")
            case .canceled, .skipped, .unknown:
                break
            }
        }
        let word = DevCopy.check(item.state)
        return word.prefix(1).uppercased() + word.dropFirst() + "."
    }
}

/// One step of an Actions job: its mark, name, state when it did not pass, and duration; the
/// failed step stands out.
struct JobStepRow: View {
    let step: JobStep
    let isFailed: Bool
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
            Image(systemName: Self.symbol(step.state))
                .symbolRenderingMode(.monochrome)
                .font(.body.weight(.semibold))
                .foregroundStyle(Self.color(step.state))
                .frame(width: HubSize.statusGlyph)
            let layout = typeSize.isAccessibilitySize
                ? AnyLayout(VStackLayout(alignment: .leading, spacing: Spacing.xxs))
                : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: Spacing.s))
            layout {
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(step.name)
                        .font(.hub.ref(.subheadline, weight: isFailed ? .semibold : .regular))
                        .foregroundStyle(.primary)
                        .fixedSize(horizontal: false, vertical: true)
                    if step.state != .passed {
                        Text(DevCopy.jobStep(step.state))
                            .font(.footnote)
                            .foregroundStyle(isFailed ? Color.hub.statusAttentionText : .secondary)
                    }
                }
                if !typeSize.isAccessibilitySize { Spacer(minLength: Spacing.s) }
                if let duration = step.duration {
                    Text(Formatters.duration(Int(duration)))
                        .font(.footnote.monospacedDigit())
                        .foregroundStyle(.secondary)
                        .fixedSize()
                }
            }
        }
        .padding(.horizontal, Spacing.cardPadding)
        .padding(.vertical, Spacing.s)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(isFailed ? Color.hub.statusAttention.opacity(DevMetrics.failedStepOpacity) : .clear)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(accessibilityText)
    }

    private var accessibilityText: String {
        var parts = [step.name, DevCopy.jobStep(step.state)]
        if let duration = step.duration { parts.append(Formatters.duration(Int(duration))) }
        return parts.joined(separator: ", ")
    }

    static func symbol(_ state: JobState) -> String {
        switch state {
        case .passed: "checkmark.circle.fill"
        case .failed: "xmark.circle.fill"
        case .canceled: "slash.circle"
        case .skipped: "minus.circle"
        case .running: "arrow.triangle.2.circlepath"
        case .queued: "circle.dotted"
        case .unknown: "questionmark.circle"
        }
    }

    static func color(_ state: JobState) -> Color {
        switch state {
        case .passed: .hub.statusOk
        case .failed: .hub.statusAttention
        case .running, .queued: .hub.statusPendingText
        case .canceled, .skipped, .unknown: .secondary
        }
    }
}

/// The failed step's lines as GitHub printed them (redacted by the hub): someone else's
/// text, monospaced, selectable, scrolled sideways rather than wrapped.
struct LogExcerpt: View {
    let log: JobLog
    let stepName: String?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(stepName.map { DevCopy.string("dev.check.log_step \($0)") } ?? DevCopy.string("dev.check.log_tail"))
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            ScrollView(.horizontal) {
                Text(verbatim: log.text)
                    .font(.hub.ref(.caption))
                    .foregroundStyle(.primary)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: true, vertical: true)
                    .padding(Spacing.m)
            }
            .scrollIndicators(.visible)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(.fill.quaternary, in: .rect(cornerRadius: Radius.thumbnail, style: .continuous))
            .accessibilityLabel(DevCopy.string("dev.check.log_label \(log.lines)"))
            .accessibilityValue(log.text)
            if log.truncated {
                Text(DevCopy.string("dev.check.log_truncated"))
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(Spacing.cardPadding)
    }
}
