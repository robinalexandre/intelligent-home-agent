import HubCore
import HubDesign
import SwiftUI

// The `ItemRow`s of the four lists (DESIGN §4.1, §6.2, §6.4).

private let english = Locale.Language(identifier: "en")

/// The Mac's comfortable 36 pt row (one-line title over a one-line context, with capsules and
/// the detail line), the iPhone's two-line 60 pt one. The Mac's 28 pt single line gives the
/// title all the width and cuts what the item waits for, which DESIGN §4.1 always shows.
private let listDensity = RowDensity.regular

/// How many change lines an unfolded row shows.
private let unfoldedLines = 3

/// The ref of a row. Under a repo sub-header the Mac drops the repo, which the sub-header
/// already gives, so the context starts with what the item waits for: `#412` · CI à réparer.
private func rowRef(_ ref: String, number: Int, underRepoHeader: Bool) -> String {
    #if os(macOS)
    underRepoHeader ? "#\(number)" : ref
    #else
    ref
    #endif
}

/// `widgets #412` · CI à réparer · 2 approbations
struct PullRequestRow: View {
    let pr: PullRequest
    var asLastSeen = false
    var indent = 0
    var isPending = false
    var underRepoHeader = false
    var unfolded: Binding<Bool>?
    var buttons: [RowActionButtons.Item] = []

    var body: some View {
        ItemRow(
            pr.title,
            titleLanguage: english,
            leading: .status(pr.devStatus, asLastSeen: asLastSeen),
            context: context,
            trailing: pr.updated.map { .age($0) } ?? .none,
            isUnread: pr.isUnread,
            unreadGender: .feminine,
            isDimmed: pr.ack != nil || pr.parked != nil || pr.status.isFinal,
            density: listDensity,
            indent: indent,
            detail: pr.parked?.why,
            capsules: DevCopy.capsules(pr.host),
            unfolded: unfolded
        ) {
            DevRowUnfold(lines: pr.changes.prefix(unfoldedLines).map { ChangeLine($0, votes: pr.votes) }, buttons: buttons, indent: indent)
        }
    }

    private var context: [ItemRow<DevRowUnfold>.Part] {
        var parts: [ItemRow<DevRowUnfold>.Part] = [.ref(rowRef(pr.ref, number: pr.number, underRepoHeader: underRepoHeader))]
        if isPending {
            parts.append(.status(CommonCopy.pendingSend, .running))
        }
        if let ack = pr.ackPhrase(), pr.ack != nil {
            parts.append(.text(ack))
        } else if let reason = pr.attentionReason {
            parts.append(.status(reason, .attention))
            if pr.waitingStatus == .quiet {
                parts.append(.text(DevCopy.waiting(pr)))
            } else {
                parts.append(.status(DevCopy.waiting(pr), pr.waitingStatus))
            }
        } else if pr.attention || pr.tone == .ok || pr.tone == .pending {
            parts.append(.status(DevCopy.waiting(pr), pr.devStatus))
        } else {
            parts.append(.text(DevCopy.waiting(pr)))
        }
        if indent > 0, let after = pr.after {
            parts.append(.text(DevCopy.string("dev.after \(after)")))
        }
        if pr.approvals > 0 {
            parts.append(.text(DevCopy.string("dev.approvals \(pr.approvals)")))
        }
        return parts
    }
}

/// `widgets #77` · Jane
struct ReviewRow: View {
    let review: ReviewRequest
    var asLastSeen = false
    var underRepoHeader = false

    var body: some View {
        ItemRow(
            review.title,
            titleLanguage: english,
            leading: .status(.waiting, asLastSeen: asLastSeen),
            context: [
                .ref(rowRef(review.ref, number: review.number, underRepoHeader: underRepoHeader)),
                .text(review.author),
                .status(DevCopy.string("dev.review.waiting"), .waiting),
            ],
            trailing: review.updated.map { .age($0) } ?? .none,
            unreadGender: .feminine,
            density: listDensity,
            capsules: DevCopy.capsules(review.host)
        )
    }
}

/// A PR merged or closed lately.
struct RecentPRRow: View {
    let pr: RecentPR
    var underRepoHeader = false

    var body: some View {
        ItemRow(
            pr.title,
            titleLanguage: english,
            leading: .status(pr.status.isMerged ? .ready : .quiet),
            context: [
                .ref(rowRef(pr.ref, number: pr.number, underRepoHeader: underRepoHeader)),
                .text(DevCopy.status(pr.status)), .ref(pr.target),
            ],
            trailing: pr.ended.map { .age($0) } ?? .none,
            isDimmed: true,
            density: listDensity,
            capsules: DevCopy.capsules(pr.host)
        )
    }
}

/// A pipeline run: `main` · push · 4 min 12 · the commit's title (DESIGN §6.4). Running rows
/// show a bar and a live elapsed time.
struct RunRow: View {
    let run: Build
    var isPending = false

    var body: some View {
        TimelineView(.periodic(from: .now, by: run.status == .running ? 1 : 60)) { timeline in
            VStack(alignment: .leading, spacing: Spacing.xs) {
                ItemRow(
                    run.pipeline,
                    leading: .status(run.devStatus, asLastSeen: run.stale),
                    context: context(now: timeline.date),
                    trailing: trailing,
                    isDimmed: run.ack != nil,
                    density: listDensity,
                    detail: lastSeen,
                    capsules: DevCopy.capsules(run.host)
                )
                if run.status == .running {
                    IndeterminateBar()
                        .padding(.leading, HubSize.statusGlyph + Spacing.m)
                        .padding(.bottom, Spacing.xs)
                }
            }
        }
    }

    private var trailing: ItemRow<EmptyView>.Trailing {
        if let date = run.ended ?? run.started ?? run.queued { return .age(date) }
        return .none
    }

    private var lastSeen: String? {
        guard run.stale, let seen = run.ended ?? run.started else { return nil }
        return DevCopy.string("dev.run.last_seen \(RelativeAge().clock(seen))")
    }

    private func context(now: Date) -> [ItemRow<EmptyView>.Part] {
        var parts: [ItemRow<EmptyView>.Part] = [.ref(run.branch), .text(DevCopy.trigger(run.trigger))]
        if isPending { parts.append(.status(CommonCopy.pendingSend, .running)) }
        if run.ack != nil {
            parts.append(.text(DevCopy.string("dev.run.acked")))
        } else {
            parts.append(.status(DevCopy.run(run.status), run.devStatus))
        }
        if let duration = run.runDuration(now: now) { parts.append(.text(duration)) }
        if !run.commit.isEmpty { parts.append(.text(run.commit)) }
        return parts
    }
}

/// `acme/widgets#9` · the latest change while unread · 3 commentaires; labels as capsules.
struct IssueRow: View {
    let issue: TrackedIssue
    var isPending = false
    var underRepoHeader = false
    var unfolded: Binding<Bool>?
    var buttons: [RowActionButtons.Item] = []

    var body: some View {
        ItemRow(
            issue.title,
            titleLanguage: english,
            leading: .status(issue.devStatus),
            context: context,
            trailing: issue.updated.map { .age($0) } ?? .none,
            isUnread: issue.unread > 0,
            unreadGender: .feminine,
            isDimmed: issue.state == .closed,
            density: listDensity,
            capsules: issue.labels,
            unfolded: unfolded
        ) {
            DevRowUnfold(lines: issue.changes.prefix(unfoldedLines).map { ChangeLine($0, issue: true) }, buttons: buttons)
        }
    }

    private var context: [ItemRow<DevRowUnfold>.Part] {
        var parts: [ItemRow<DevRowUnfold>.Part] = [.ref(rowRef(issue.ref, number: issue.number, underRepoHeader: underRepoHeader))]
        if isPending { parts.append(.status(CommonCopy.pendingSend, .running)) }
        // The latest change while unread, in the context line (the detail line is too faint
        // for it), before the count, so a narrow row cuts the count and not the news; the
        // state only when that change does not already say it.
        if let latestChange {
            parts.append(.text(latestChange.headline))
        }
        if issue.state == .closed && latestChange?.tellsState != true {
            parts.append(.text(DevCopy.issueState(issue)))
        }
        parts.append(.text(DevCopy.string("dev.issue.comments \(issue.comments)")))
        return parts
    }

    private var latestChange: ChangeLine? {
        guard issue.unread > 0, let change = issue.changes.first else { return nil }
        return ChangeLine(change, issue: true)
    }
}

/// What an unfolded row shows (DESIGN §4.1): the latest change lines, then the primary buttons.
struct DevRowUnfold: View {
    let lines: [ChangeLine]
    let buttons: [RowActionButtons.Item]
    var indent = 0

    var body: some View {
        // `ItemRow` lines the unfolded area up with the title but proposes it the whole row's
        // width, so a long line would push the row past the screen: it takes the title
        // column's width only.
        TitleColumnWidth(inset: HubSize.statusGlyph + Spacing.m + CGFloat(indent) * (Spacing.l + Spacing.m)) {
            content
        }
    }

    private var content: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            ForEach(lines) { line in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                    Image(systemName: line.symbol)
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(line.rowHeadline)
                            .font(.hub.rowContext)
                            .foregroundStyle(.secondary)
                            .lineLimit(2)
                        if let excerpt = line.rowExcerpt {
                            Text(verbatim: excerpt)
                                .font(.hub.rowContext)
                                .foregroundStyle(.tertiary)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                    }
                }
                .accessibilityElement(children: .combine)
            }
            if lines.isEmpty {
                Text(DevCopy.string("dev.unfold.no_news"))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
            }
            if !buttons.isEmpty {
                RowActionButtons(buttons)
                    #if os(iOS)
                    .tint(Color.hub.tint)
                    #endif
                    .padding(.top, Spacing.xs)
            }
        }
    }
}

/// Lays its content out in the proposed width less `inset`, and says it is that wide.
private struct TitleColumnWidth: Layout {
    let inset: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width.map { max(0, $0 - inset) }
        let size = subviews.first?.sizeThatFits(ProposedViewSize(width: width, height: proposal.height)) ?? .zero
        return CGSize(width: width ?? size.width, height: size.height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        subviews.first?.place(at: bounds.origin, proposal: ProposedViewSize(width: bounds.width, height: bounds.height))
    }
}
