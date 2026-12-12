import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// PR detail (DESIGN §6.3): header, state card, Nouveautés, CI, votes, description, infos, the
/// action bar by state, its menu, the host-action dialogs and the Azure DevOps rules.
struct PullRequestDetailView: View {
    @Environment(\.paneContext) private var paneContext
    let id: String

    @Environment(DevStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @Environment(Router.self) private var router
    @Environment(\.openURL) private var openURL
    @Environment(\.dismiss) private var dismiss
    @Environment(AppModel.self) private var model: AppModel?
    @State private var shownChanges: [Change]?
    @State private var confirmation: HostConfirmation?
    @State private var showsFullDescription = false
    @State private var width = MeasuredWidth(wideFrom: DevMetrics.twoColumnDetail)
    @State private var isWorking = false
    /// The PR as it was when "Ne plus suivre" took it away, drawn while the detail leaves.
    @State private var leaving: PullRequest?

    var body: some View {
        Group {
            if let pr = store.pullRequest(id) ?? leaving {
                content(pr)
            } else if let recent = store.recent(id) {
                RecentPRDetail(pr: recent)
            } else {
                DevMissingItem(route: .dev(.pullRequest(id: id))) { [id] in $0.pullRequest(id) != nil || $0.recent(id) != nil }
            }
        }
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
    }

    private var actions: DevActions {
        DevActions(store: store, toasts: toasts, router: router, openURL: openURL)
    }

    private var isOffline: Bool { store.state.error?.isConnectivity == true }

    // MARK: Content

    private func content(_ pr: PullRequest) -> some View {
        let asLastSeen = store.activity?.isAsLastSeen(pr.host) ?? false
        let changes = shownChanges ?? (pr.isUnread ? pr.changes : [])
        return DetailColumn {
            header(pr)
            stateCard(pr, asLastSeen: asLastSeen)
            if pr.isWork { workCaption }
            if width.isWide {
                HStack(alignment: .top, spacing: Spacing.xxl) {
                    if !changes.isEmpty { news(changes, pr: pr).frame(maxWidth: .infinity) }
                    ci(pr).frame(maxWidth: .infinity)
                }
            } else {
                if !changes.isEmpty { news(changes, pr: pr) }
                ci(pr)
            }
            if showsFiles(pr) { filesRow(pr) }
            if showsConversation(pr) { PullRequestConversationSection(pr: pr) }
            if !pr.votes.isEmpty { votes(pr) }
            description(pr)
            infos(pr)
        }
        .measuresWidth($width)
        .navigationTitle(pr.ref)
        .toolbar { toolbar(pr) }
        .confirmationDialog(
            confirmation?.title ?? "", isPresented: Binding { confirmation != nil } set: { if !$0 { confirmation = nil } },
            titleVisibility: .visible, presenting: confirmation
        ) { confirmation in
            Button(confirmation.button, role: confirmation.isDestructive ? .destructive : nil) { run(confirmation, pr: pr) }
            Button(CommonCopy.cancel, role: .cancel) {}
        }
        .sensoryFeedback(.warning, trigger: confirmation) { _, new in new != nil }
        // "Fusionner" on a notification lands here and asks once, as the bar's button does.
        .onChange(of: model?.notifications.pendingMerge, initial: true) { _, pending in
            guard let model, pending == pr.id else { return }
            model.notifications.pendingMerge = nil
            if pr.canMerge && pr.hostActions { confirmation = .merge(pr.ref, pr.target) }
        }
        .menuBarActions(\.itemActions, itemActions(pr))
        .task(id: pr.id) {
            if shownChanges == nil, pr.isUnread { shownChanges = pr.changes }
            guard pr.isUnread else { return }
            try? await Task.sleep(for: .seconds(1.5))
            guard !Task.isCancelled, store.pullRequest(pr.id)?.isUnread == true else { return }
            actions.quietly(silent: true) { store.markRead(pr: pr.id) }
        }
    }

    private func header(_ pr: PullRequest) -> some View {
        DetailHeader(title: pr.title, subtitle: "\(pr.source) → \(pr.target)") {
            HostCapsule(host: pr.host)
            if let note = DevCopy.trackingNote(pr) {
                Chip(note, symbol: "person.fill", tone: .neutral, size: .small)
            }
            if pr.isReviewAsked && pr.trackingNote != .reviewRequested {
                Chip(DevCopy.string("dev.note.review_requested"), symbol: "eye", tone: .neutral, size: .small)
            }
            if let after = pr.after {
                if let base = store.activity?.prs.first(where: { $0.number == after && $0.repo == pr.repo }) {
                    NavigationLink(value: Route.dev(.pullRequest(id: base.id))) {
                        Chip(DevCopy.string("dev.after \(after)"), symbol: "arrow.turn.down.right", tone: .tint, size: .small)
                    }
                    .buttonStyle(.plain)
                } else {
                    Chip(DevCopy.string("dev.after \(after)"), symbol: "arrow.turn.down.right", tone: .neutral, size: .small)
                }
            }
            if store.pending.contains(pr.id) {
                Chip(CommonCopy.pendingSend, symbol: "arrow.triangle.2.circlepath", tone: .status(.running), size: .small)
            }
        }
    }

    private func stateCard(_ pr: PullRequest, asLastSeen: Bool) -> some View {
        StateCard(
            status: pr.devStatus, sentence: (pr.attentionReason.map { $0 + ". " } ?? "") + DevCopy.waiting(pr) + ".",
            asLastSeen: asLastSeen
        ) {
            if pr.isWork, let checked = pr.checked {
                StateLine(symbol: "desktopcomputer", text: DevCopy.string("dev.work.seen \(RelativeAge().ago(checked))"))
            }
            if pr.isReviewAsked && !pr.reviewed {
                StateLine(symbol: "eye", text: DevCopy.string("dev.review.sentence"))
            }
            if pr.conflicts {
                StateLine(symbol: "arrow.triangle.merge", text: DevCopy.string("dev.state.conflict \(pr.target)"),
                    actionTitle: sendsToSession(pr) ? DevCopy.string("dev.action.send_to_session") : nil
                ) {
                    router.open(.dev(.sendToSession(.conflict(pr: pr.id))))
                }
            }
            if pr.ack != nil {
                StateLine(
                    symbol: "bell.slash.fill", text: ackSentence(pr), actionTitle: DevCopy.string("dev.action.reactivate")
                ) {
                    actions.undoable(DevCopy.string("dev.toast.reactivated \(pr.ref)"), symbol: "bell.fill") {
                        store.unacknowledge(pr: pr.id)
                    }
                }
            }
            if let parked = pr.parked {
                StateLine(symbol: "moon.fill", text: parkSentence(parked), actionTitle: DevCopy.string("dev.action.resume")) {
                    actions.undoable(DevCopy.string("dev.toast.resumed \(pr.ref)"), symbol: "sun.max.fill") {
                        store.unpark(pr: pr.id)
                    }
                }
            }
        }
    }

    private func ackSentence(_ pr: PullRequest) -> String {
        guard let ack = pr.ack else { return "" }
        var text: String
        if let day = ack.untilDay, let date = day.start(in: .current) {
            text = DevCopy.string("dev.state.acked_until \(RelativeAge().shortDate(date, now: .now))")
        } else {
            text = DevCopy.string("dev.state.acked")
        }
        if !ack.note.isEmpty { text += " · " + ack.note }
        return text
    }

    private func parkSentence(_ parked: Parked) -> String {
        var text = parked.at.map { DevCopy.string("dev.state.parked_since \(RelativeAge().shortDate($0, now: .now))") }
            ?? DevCopy.string("dev.state.parked")
        if let why = parked.why, !why.isEmpty { text += " · " + why }
        return text
    }

    private func news(_ changes: [Change], pr: PullRequest) -> some View {
        let lines = changes.map { ChangeLine($0, votes: pr.votes) }
        // A person's comment goes to the PR's session as it was written, file included.
        let sendable = sendsToSession(pr) ? Dictionary(changes.filter(\.isHumanComment).map { ($0.id, $0) }) { first, _ in first } : [:]
        return DetailSection(DevCopy.string("dev.detail.news"), count: lines.count) {
            CardRows(items: lines) { line in
                if let change = sendable[line.id] {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        ChangeRow(line: line)
                        Button(DevCopy.string("dev.action.send_to_session"), systemImage: "paperplane") {
                            router.open(.dev(.sendToSession(.comment(change, pr: pr.id))))
                        }
                        .font(.footnote.weight(.semibold))
                        .buttonStyle(.borderless)
                        .tint(Color.hub.tint)
                        .hubTouchTarget(width: false)
                        .padding(.leading, HubSize.statusGlyph + Spacing.m)
                    }
                } else {
                    ChangeRow(line: line)
                }
            }
        }
    }

    /// "Envoyer à la session" on what this PR needs: where the hub offers it, on a PR still open.
    private func sendsToSession(_ pr: PullRequest) -> Bool {
        HubCapabilities.sendingToSessions && !pr.status.isFinal
    }

    private func ci(_ pr: PullRequest) -> some View {
        let canRerun = pr.hostActions && !pr.isWork && !pr.status.isFinal
        return DetailSection(title: DevCopy.string("dev.detail.ci"), accessory: {
            Text(DevCopy.ciSummary(pr))
                .font(.footnote.weight(.medium))
                .foregroundStyle(pr.ciState == .failed ? Color.hub.statusAttentionText : pr.ciState == .green ? Color.hub.statusOkText : .secondary)
        }) {
            if pr.checks.isEmpty {
                Text(DevCopy.string("dev.ci.no_checks"))
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .padding(Spacing.cardPadding)
            } else {
                VStack(alignment: .leading, spacing: 0) {
                    CardRows(items: pr.checks) { check in
                        checkRow(check, pr: pr, canRerun: canRerun)
                    }
                    if canDiagnose(pr) {
                        Divider()
                        diagnoseRow(pr)
                        if sendsToSession(pr) {
                            Divider()
                            sendRow(pr)
                        }
                    }
                }
            }
        }
    }

    /// A red CI on an open PR can always be handed to Claude, whatever else the PR waits for.
    private func canDiagnose(_ pr: PullRequest) -> Bool {
        pr.hasFailedCI && !pr.status.isFinal
    }

    private func diagnose(_ pr: PullRequest) {
        router.open(.dev(.delegate(.init(kind: .pr, id: pr.id), mode: .diagnose)))
    }

    private func diagnoseRow(_ pr: PullRequest) -> some View {
        Button { diagnose(pr) } label: {
            HStack(spacing: Spacing.m) {
                Image(systemName: "sparkles")
                    .foregroundStyle(Color.hub.tint)
                    .frame(width: HubSize.statusGlyph)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(DevCopy.string("dev.action.diagnose")).font(.subheadline.weight(.semibold)).foregroundStyle(Color.hub.tint)
                    Text(DevCopy.string("dev.ci.diagnose.detail")).font(.footnote).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
            }
            .padding(.horizontal, Spacing.cardPadding)
            .padding(.vertical, Spacing.m)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
    }

    /// "Envoyer à la session": the first failed check, its job and log tail, to the PR's session.
    private func sendRow(_ pr: PullRequest) -> some View {
        Button {
            router.open(.dev(.sendToSession(.failedCheck(pr.failedChecks.first?.name, pr: pr.id))))
        } label: {
            HStack(spacing: Spacing.m) {
                Image(systemName: "paperplane")
                    .foregroundStyle(Color.hub.tint)
                    .frame(width: HubSize.statusGlyph)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(DevCopy.string("dev.action.send_to_session")).font(.subheadline.weight(.semibold)).foregroundStyle(Color.hub.tint)
                    Text(DevCopy.string("dev.ci.send.detail")).font(.footnote).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
            }
            .padding(.horizontal, Spacing.cardPadding)
            .padding(.vertical, Spacing.m)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
    }

    /// "Fichiers modifiés": where the hub reads a GitHub PR's files.
    private func showsFiles(_ pr: PullRequest) -> Bool {
        HubCapabilities.readingPullRequestFiles && pr.host == .github
    }

    private func filesRow(_ pr: PullRequest) -> some View {
        let count = store.files(pr: pr.id).value?.changedFiles
        let detail = HubCapabilities.askingAboutHunks && !pr.status.isFinal
            ? DevCopy.string("dev.files.row.detail") : DevCopy.string("dev.files.row.detail.read")
        return NavigationLink(value: Route.dev(.pullRequestFiles(id: pr.id))) {
            HStack(spacing: Spacing.m) {
                Image(systemName: "doc.text.magnifyingglass")
                    .foregroundStyle(Color.hub.tint)
                    .frame(width: HubSize.statusGlyph)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(DevCopy.string("dev.files.title")).font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                    Text(detail).font(.footnote).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: Spacing.s)
                if let count {
                    Text(count, format: .number)
                        .font(.subheadline.monospacedDigit())
                        .foregroundStyle(.secondary)
                        .accessibilityLabel(DevCopy.string("dev.files.count \(count)"))
                }
                Image(systemName: "chevron.forward")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(.secondary)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, Spacing.cardPadding)
            .padding(.vertical, Spacing.m)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.hubSecondaryGroupedBackground, in: .rect(cornerRadius: Radius.card, style: .continuous))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
    }

    /// "Conversation": where the hub reads a GitHub PR's conversation and acts in it.
    private func showsConversation(_ pr: PullRequest) -> Bool {
        HubCapabilities.actingOnPullRequests && pr.host == .github
    }

    /// The conversation, where the server may change this open PR: ready or draft, close.
    private func openConversation(_ pr: PullRequest) -> PullRequestConversation? {
        guard showsConversation(pr), !pr.status.isFinal, let talk = store.conversation(pr: pr.id).value, talk.actsOnOpenPR
        else { return nil }
        return talk
    }

    /// Every check opens its detail: the steps and log of a GitHub Actions job, the host's
    /// link for the others.
    private func checkRow(_ check: Check, pr: PullRequest, canRerun: Bool) -> some View {
        let row = CheckRow(check: check, canRerun: canRerun, isOffline: isOffline, opensSteps: true) {
            confirmation = .rerunCheck(check.name, pr.ref)
        } open: { actions.open($0) }
        return NavigationLink(value: Route.dev(.checkSteps(pullRequest: pr.id, check: check.name))) { row }
            .buttonStyle(.plain)
    }

    private func votes(_ pr: PullRequest) -> some View {
        DetailSection(DevCopy.string("dev.detail.votes"), count: pr.votes.count) {
            CardRows(items: pr.votes) { vote in
                HStack(spacing: Spacing.m) {
                    Image(systemName: Self.voteSymbol(vote.vote))
                        .symbolRenderingMode(.monochrome)
                        .foregroundStyle(Self.voteColor(vote.vote))
                        .frame(width: HubSize.statusGlyph)
                        .accessibilityHidden(true)
                    Text(vote.reviewer).font(.subheadline.weight(.medium))
                    Spacer(minLength: Spacing.s)
                    Text(DevCopy.vote(vote.vote))
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.trailing)
                }
                .accessibilityElement(children: .combine)
            }
        }
    }

    static func voteSymbol(_ vote: VoteValue) -> String {
        switch vote {
        case .approved, .approvedWithSuggestions: "hand.thumbsup.fill"
        case .waitingForAuthor: "hourglass"
        case .rejected: "hand.thumbsdown.fill"
        case .changesRequested: "pencil.circle.fill"
        case .unknown: "circle"
        }
    }

    static func voteColor(_ vote: VoteValue) -> Color {
        switch vote {
        case .approved, .approvedWithSuggestions: .hub.statusOk
        case .waitingForAuthor: .hub.statusPendingText
        case .rejected, .changesRequested: .hub.statusAttention
        case .unknown: .secondary
        }
    }

    @ViewBuilder
    private func description(_ pr: PullRequest) -> some View {
        let lines = pr.descriptionLines
        DetailSection(DevCopy.string("dev.detail.description")) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                if pr.description.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    Text(DevCopy.string("dev.detail.no_description"))
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                } else {
                    let shown = showsFullDescription ? lines : Array(lines.prefix(40))
                    Text(verbatim: shown.joined(separator: "\n"))
                        .font(.hub.body)
                        .typesettingLanguage(.explicit(.init(identifier: "en")))
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                    if lines.count > 40 {
                        Button(showsFullDescription ? DevCopy.string("dev.detail.show_less") : DevCopy.string("dev.detail.show_all")) {
                            withAnimation(HubMotion.spring) { showsFullDescription.toggle() }
                        }
                        .font(.subheadline.weight(.semibold))
                        .buttonStyle(.borderless)
                        .tint(Color.hub.tint)
                    }
                }
            }
            .padding(Spacing.cardPadding)
        }
    }

    private func infos(_ pr: PullRequest) -> some View {
        let ages = RelativeAge()
        var rows: [(String, String, Bool)] = [(DevCopy.string("dev.info.branches"), "\(pr.source) → \(pr.target)", true)]
        if let note = DevCopy.trackingNote(pr) { rows.append((DevCopy.string("dev.info.tracked"), note, false)) }
        if let updated = pr.updated { rows.append((DevCopy.string("dev.info.updated"), ages.ago(updated), false)) }
        if let checked = pr.checked { rows.append((DevCopy.string("dev.info.checked"), ages.ago(checked), false)) }
        return DetailSection(DevCopy.string("dev.detail.infos")) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                ForEach(rows, id: \.0) { row in
                    InfoRow(label: row.0, value: row.1, monospaced: row.2)
                }
            }
            .padding(Spacing.cardPadding)
        }
    }

    private var workCaption: some View {
        Label(DevCopy.string("dev.work.host_only"), systemImage: "building.2")
            .font(.footnote)
            .foregroundStyle(.secondary)
            .padding(.horizontal, Spacing.xs)
    }

    // MARK: Action bar (DESIGN §6.3, §19.4)

    private enum Primary {
        case merge, approve, acknowledge, open
    }

    private func primary(_ pr: PullRequest) -> Primary {
        if pr.isWork || pr.status.isFinal { return .open }
        if pr.canMerge && pr.hostActions { return .merge }
        if (pr.trackingNote == .reviewRequested || pr.isReviewAsked) && !pr.reviewed && pr.hostActions { return .approve }
        if pr.attention { return .acknowledge }
        return .open
    }

    @ToolbarContentBuilder
    private func toolbar(_ pr: PullRequest) -> some ToolbarContent {
        ToolbarItem(placement: barPlacement) {
            primaryButton(pr)
        }
        ToolbarItem(placement: barPlacement) {
            moreMenu(pr)
        }
    }

    private var barPlacement: ToolbarItemPlacement {
        #if os(iOS)
        DevBar.placement(besideList: paneContext.isDetailPane)
        #else
        .primaryAction
        #endif
    }

    @ViewBuilder
    private func primaryButton(_ pr: PullRequest) -> some View {
        switch primary(pr) {
        case .merge:
            DevBarButton(DevCopy.string("dev.action.merge"), systemImage: "arrow.triangle.merge") {
                confirmation = .merge(pr.ref, pr.target)
            }
            .disabled(isOffline || isWorking)
            .devProminent()
        case .approve:
            DevBarButton(DevCopy.string("dev.action.approve"), systemImage: "checkmark.seal") {
                confirmation = .approve(pr.ref)
            }
            .disabled(isOffline || isWorking)
            .devProminent()
        case .acknowledge:
            DevBarButton(DevCopy.string("dev.action.ack"), systemImage: "bell.slash") {
                PRActions.acknowledgeNow(pr, actions)
            }
            .devProminent()
        case .open:
            DevBarButton(pr.isWork ? DevCopy.string("dev.action.open_ado") : DevCopy.string("dev.action.open"), systemImage: "safari") {
                actions.open(pr.devURL)
            }
        }
    }

    private func moreMenu(_ pr: PullRequest) -> some View {
        Menu {
            let host = pr.hostActions && !pr.isWork && !pr.status.isFinal
            if host {
                Section {
                    if !pr.reviewed && primary(pr) != .approve {
                        Button(DevCopy.string("dev.action.approve"), systemImage: "checkmark.seal") { confirmation = .approve(pr.ref) }
                            .disabled(isOffline)
                    }
                    if pr.checks.contains(where: { $0.canRerun && ($0.state == .failed || $0.state == .broken) }) {
                        Button(DevCopy.string("dev.action.rerun_ci"), systemImage: "arrow.clockwise") {
                            confirmation = .rerunCI(pr.ref)
                        }
                        .disabled(isOffline)
                    }
                } footer: {
                    if isOffline { Text(CommonCopy.unavailableOffline) }
                }
            }
            if let talk = openConversation(pr) {
                Section {
                    if talk.draft {
                        Button(DevCopy.string("dev.action.ready"), systemImage: "eye") {
                            confirmation = .ready(pr.ref, head: talk.head)
                        }
                    } else {
                        Button(DevCopy.string("dev.action.to_draft"), systemImage: "pencil.circle") {
                            confirmation = .draft(pr.ref, head: talk.head)
                        }
                    }
                    Button(DevCopy.string("dev.action.close_pr"), systemImage: "xmark.circle", role: .destructive) {
                        confirmation = .close(pr.ref, head: talk.head)
                    }
                }
                .disabled(isOffline)
            }
            Section {
                if primary(pr) != .acknowledge && pr.attention {
                    Button(DevCopy.string("dev.action.ack"), systemImage: "bell.slash") { PRActions.acknowledgeNow(pr, actions) }
                }
                Button(DevCopy.string("dev.action.ack_options"), systemImage: "bell.badge.slash") {
                    router.open(.dev(.ackPullRequest(id: pr.id)))
                }
                if pr.ack != nil {
                    Button(DevCopy.string("dev.action.reactivate"), systemImage: "bell") { PRActions.reactivateNow(pr, actions) }
                }
                if pr.parked == nil {
                    Button(DevCopy.string("dev.action.park_options"), systemImage: "moon") { router.open(.dev(.park(pullRequest: pr.id))) }
                } else {
                    Button(DevCopy.string("dev.action.resume"), systemImage: "sun.max") { PRActions.resumeNow(pr, actions) }
                }
            }
            Section {
                if canDiagnose(pr) {
                    Button(DevCopy.string("dev.action.diagnose"), systemImage: "sparkles") { diagnose(pr) }
                } else {
                    Button(DevCopy.string("dev.action.delegate"), systemImage: "sparkles") {
                        router.open(.dev(.delegate(.init(kind: .pr, id: pr.id), mode: pr.delegateFocus)))
                    }
                }
                Button(DevCopy.string("dev.action.copy_prompt"), systemImage: "text.badge.plus") { copyPrompt(pr) }
                if sendsToSession(pr), let request = SessionMessageDraftRequest.suggested(for: pr) {
                    Button(DevCopy.string("dev.action.send_to_session"), systemImage: "paperplane") {
                        router.open(.dev(.sendToSession(request)))
                    }
                }
            }
            Section {
                Button(pr.isWork ? DevCopy.string("dev.action.open_ado") : DevCopy.string("dev.action.open_browser"), systemImage: "safari") {
                    actions.open(pr.devURL)
                }
                Button(DevCopy.string("dev.action.copy_link"), systemImage: "link") {
                    actions.copy(pr.url, toast: DevCopy.string("dev.toast.link_copied"))
                }
            }
            Section {
                Button(DevCopy.string("dev.action.ack_repo"), systemImage: "bell.slash.circle") {
                    actions.undoable(DevCopy.string("dev.toast.acked_repo \(pr.repo)"), symbol: "bell.slash.fill") {
                        store.acknowledgeAll(repo: pr.repo, host: pr.host)
                    }
                }
                Button(DevCopy.string("dev.action.stop_watching"), systemImage: "eye.slash", role: .destructive) {
                    stopWatching(pr)
                }
            }
        } label: {
            Label(CommonCopy.more, systemImage: "ellipsis")
        }
    }

    private func copyPrompt(_ pr: PullRequest) {
        Task {
            do throws(APIError) {
                let draft = try await store.draft(HandoffDraftRequest(about: .init(kind: .pr, id: pr.id), mode: pr.attention ? .fix : .review))
                actions.copy(draft.prompt, toast: DevCopy.string("dev.toast.prompt_copied"))
            } catch {
                actions.failed(error, retry: { copyPrompt(pr) })
            }
        }
    }

    private func run(_ confirmation: HostConfirmation, pr: PullRequest) {
        isWorking = true
        Task {
            defer { isWorking = false }
            switch confirmation {
            case .merge:
                _ = await actions.host(DevCopy.string("dev.toast.merged \(pr.ref)"), symbol: "arrow.triangle.merge") {
                    () async throws(APIError) in try await store.merge(pr: pr.id)
                }
            case .approve:
                _ = await actions.host(DevCopy.string("dev.toast.approved \(pr.ref)"), symbol: "checkmark.seal.fill") {
                    () async throws(APIError) in try await store.approve(pr: pr.id)
                }
            case .rerunCheck(let name, _):
                _ = await actions.host(DevCopy.string("dev.toast.rerun \(name)"), symbol: "arrow.clockwise") {
                    () async throws(APIError) in try await store.rerun(check: name, pr: pr.id)
                }
            case .rerunCI:
                let failed = pr.checks.filter { $0.canRerun && ($0.state == .failed || $0.state == .broken) }
                _ = await actions.host(DevCopy.string("dev.toast.rerun_ci"), symbol: "arrow.clockwise") {
                    () async throws(APIError) in
                    for check in failed { try await store.rerun(check: check.name, pr: pr.id) }
                }
            case .ready(_, let head), .draft(_, let head):
                let draft = confirmation.isDraft
                let success = draft ? DevCopy.string("dev.toast.drafted \(pr.ref)") : DevCopy.string("dev.toast.readied \(pr.ref)")
                await actions.onConversation(success, symbol: draft ? "pencil.circle.fill" : "eye.fill") {
                    () async throws(APIError) in try await store.setDraft(pr: pr.id, head: head, draft: draft)
                }
            case .close(_, let head):
                await actions.onConversation(DevCopy.string("dev.toast.closed \(pr.ref)"), symbol: "xmark.circle.fill") {
                    () async throws(APIError) in try await store.setState(pr: pr.id, head: head, .closed)
                }
            case .reopen(_, let head):
                await actions.onConversation(DevCopy.string("dev.toast.reopened \(pr.ref)"), symbol: "arrow.uturn.backward.circle.fill") {
                    () async throws(APIError) in try await store.setState(pr: pr.id, head: head, .open)
                }
            case .rerunRun:
                break
            }
        }
    }

    private func itemActions(_ pr: PullRequest) -> ItemActions {
        let actions = actions
        var result = ItemActions()
        if pr.isUnread {
            result.markDone = { actions.quietly { actions.store.markRead(pr: pr.id) } }
        }
        if pr.attention {
            result.acknowledge = { PRActions.acknowledgeNow(pr, actions) }
        }
        result.park = {
            if pr.parked == nil {
                actions.router.open(.dev(.park(pullRequest: pr.id)))
            } else {
                PRActions.resumeNow(pr, actions)
            }
        }
        result.snooze = { actions.router.open(.dev(.snoozePullRequest(id: pr.id))) }
        result.openInBrowser = { actions.open(pr.devURL) }
        result.copyLink = { actions.copy(pr.url, toast: DevCopy.string("dev.toast.link_copied")) }
        result.copyAsPrompt = { copyPrompt(pr) }
        result.delete = { stopWatching(pr) }
        return result
    }

    private func stopWatching(_ pr: PullRequest) {
        leaving = pr
        PRActions.stopWatchingNow(pr, actions) { dismiss() }
    }
}

/// What a host-action dialog asks (DESIGN §4.4): it names the object.
enum HostConfirmation: Hashable, Identifiable {
    case merge(String, String)
    case approve(String)
    case rerunCheck(String, String)
    case rerunCI(String)
    case rerunRun(String)
    /// A PR's conversation actions (§7.4): the PR and the head commit they act at.
    case ready(String, head: String)
    case draft(String, head: String)
    case close(String, head: String)
    case reopen(String, head: String)

    var id: Self { self }

    var title: String {
        switch self {
        case .merge(let ref, let target): DevCopy.string("dev.confirm.merge \(ref) \(target)")
        case .approve(let ref): DevCopy.string("dev.confirm.approve \(ref)")
        case .rerunCheck(let name, let ref): DevCopy.string("dev.confirm.rerun_check \(name) \(ref)")
        case .rerunCI(let ref): DevCopy.string("dev.confirm.rerun_ci \(ref)")
        case .rerunRun(let title): DevCopy.string("dev.confirm.rerun_run \(title)")
        case .ready(let ref, let head): DevCopy.string("dev.confirm.ready \(ref) \(Self.short(head))")
        case .draft(let ref, let head): DevCopy.string("dev.confirm.draft \(ref) \(Self.short(head))")
        case .close(let ref, let head): DevCopy.string("dev.confirm.close \(ref) \(Self.short(head))")
        case .reopen(let ref, let head): DevCopy.string("dev.confirm.reopen \(ref) \(Self.short(head))")
        }
    }

    var button: String {
        switch self {
        case .merge: DevCopy.string("dev.confirm.merge.button")
        case .approve: DevCopy.string("dev.action.approve")
        case .rerunCheck, .rerunCI, .rerunRun: DevCopy.string("dev.action.rerun")
        case .ready: DevCopy.string("dev.action.ready")
        case .draft: DevCopy.string("dev.action.to_draft")
        case .close: DevCopy.string("dev.action.close_pr")
        case .reopen: DevCopy.string("dev.action.reopen_pr")
        }
    }

    var isDestructive: Bool {
        if case .close = self { return true }
        return false
    }

    var isDraft: Bool {
        if case .draft = self { return true }
        return false
    }

    private static func short(_ head: String) -> String { String(head.prefix(7)) }
}

/// A PR merged or closed lately: what is left of it.
struct RecentPRDetail: View {
    let pr: RecentPR
    @Environment(\.openURL) private var openURL
    @Environment(DevStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @Environment(Router.self) private var router
    @State private var confirmation: HostConfirmation?
    @State private var isWorking = false

    /// A GitHub PR closed without being merged can be reopened, where the server may act (§7.4).
    private var readsConversation: Bool {
        HubCapabilities.actingOnPullRequests && pr.host == .github && pr.status == .closed
    }

    private var reopenable: PullRequestConversation? {
        guard readsConversation, let talk = store.conversation(pr: pr.id).value, talk.canReopen else { return nil }
        return talk
    }

    var body: some View {
        DetailColumn {
            DetailHeader(title: pr.title, subtitle: pr.ref) {
                HostCapsule(host: pr.host)
            }
            StateCard(status: pr.status.isMerged ? .ready : .quiet, sentence: DevCopy.status(pr.status) + ".") {
                if let ended = pr.ended {
                    StateLine(symbol: "clock", text: RelativeAge().ago(ended))
                }
            }
            DetailSection(DevCopy.string("dev.detail.infos")) {
                VStack(alignment: .leading, spacing: Spacing.m) {
                    InfoRow(label: DevCopy.string("dev.info.target"), value: pr.target, monospaced: true)
                    InfoRow(label: DevCopy.string("dev.info.reviewed"), value: pr.reviewed ? DevCopy.string("dev.info.yes") : DevCopy.string("dev.info.no"))
                }
                .padding(Spacing.cardPadding)
            }
        }
        .navigationTitle(pr.ref)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button(pr.host.isWork ? DevCopy.string("dev.action.open_ado") : DevCopy.string("dev.action.open"), systemImage: "safari") {
                    if let url = pr.devURL { openURL(url) }
                }
            }
            if let talk = reopenable {
                ToolbarItem(placement: .primaryAction) {
                    Menu {
                        Button(DevCopy.string("dev.action.reopen_pr"), systemImage: "arrow.uturn.backward.circle") {
                            confirmation = .reopen(pr.ref, head: talk.head)
                        }
                        .disabled(store.state.error?.isConnectivity == true || isWorking)
                    } label: {
                        Label(CommonCopy.more, systemImage: "ellipsis")
                    }
                }
            }
        }
        .confirmationDialog(
            confirmation?.title ?? "", isPresented: Binding { confirmation != nil } set: { if !$0 { confirmation = nil } },
            titleVisibility: .visible, presenting: confirmation
        ) { confirmation in
            Button(confirmation.button) { reopen(confirmation) }
            Button(CommonCopy.cancel, role: .cancel) {}
        }
        .sensoryFeedback(.warning, trigger: confirmation) { _, new in new != nil }
        .task(id: pr.id) {
            if readsConversation { await store.loadConversation(pr: pr.id) }
        }
    }

    private func reopen(_ confirmation: HostConfirmation) {
        guard case .reopen(_, let head) = confirmation else { return }
        isWorking = true
        let actions = DevActions(store: store, toasts: toasts, router: router, openURL: openURL)
        Task {
            defer { isWorking = false }
            await actions.onConversation(DevCopy.string("dev.toast.reopened \(pr.ref)"), symbol: "arrow.uturn.backward.circle.fill") {
                () async throws(APIError) in try await store.setState(pr: pr.id, head: head, .open)
            }
        }
    }
}
