import HubCore
import SwiftUI

/// "GitHub · il y a 4 min" in list headers and footers, one per source (DESIGN §4.4).
/// Plain while fresh, amber with `exclamationmark.triangle` once aging; tapping shows the exact
/// time and computer. A source reporting errors adds the yellow "veille" chip.
public struct FreshnessChip: View {
    let freshness: Freshness
    let ages: RelativeAge
    @State private var showsDetail = false
    @State private var showsErrors = false

    public init(_ freshness: Freshness, ages: RelativeAge = RelativeAge()) {
        self.freshness = freshness
        self.ages = ages
    }

    public var body: some View {
        TimelineView(.periodic(from: .now, by: 30)) { context in
            HStack(spacing: Spacing.s) {
                chip(now: HubClock.now(after: context.date))
                if !freshness.errors.isEmpty { errorChip }
            }
        }
    }

    private func chip(now: Date) -> some View {
        let level = freshness.level(now: now)
        return Button {
            showsDetail = true
        } label: {
            HStack(spacing: Spacing.xs) {
                if level > .fresh {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .symbolRenderingMode(.monochrome)
                        .foregroundStyle(Color.hub.statusPendingText)
                }
                Text(freshness.chipText(now: now, ages: ages))
                    .monospacedDigit()
                    .foregroundStyle(level > .fresh ? Color.hub.statusPendingText : .secondary)
            }
            .font(.hub.meta)
            .padding(.vertical, 4)
            .padding(.horizontal, level > .fresh ? 8 : 0)
            .background {
                if level > .fresh { Capsule().fill(Color.hub.statusPending.opacity(0.16)) }
            }
            .hubTouchTarget(width: false)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(level > .fresh ? freshness.spokenText(now: now, ages: ages) : freshness.chipText(now: now, ages: ages))
        .popover(isPresented: $showsDetail) {
            FreshnessDetail(freshness: freshness, ages: ages, now: now)
                .presentationCompactAdaptation(.popover)
        }
    }

    private var errorChip: some View {
        Button {
            showsErrors = true
        } label: {
            Chip(CommonCopy.string("freshness.errors"), symbol: "exclamationmark.triangle.fill", tone: .status(.waiting), size: .small)
                .hubTouchTarget(width: false)
        }
        .buttonStyle(.plain)
        .popover(isPresented: $showsErrors) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                ForEach(freshness.errors, id: \.self) { error in
                    Text(verbatim: error)
                        .font(.hub.ref(.footnote))
                        .textSelection(.enabled)
                }
            }
            .padding(Spacing.l)
            .frame(maxWidth: 360, alignment: .leading)
            .presentationCompactAdaptation(.popover)
        }
    }
}

struct FreshnessDetail: View {
    let freshness: Freshness
    let ages: RelativeAge
    let now: Date

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(freshness.source.name)
                .font(.hub.cardTitle)
            Text(freshness.detailText(now: now, ages: ages))
                .font(.hub.footnote)
                .foregroundStyle(.secondary)
            if freshness.source == .work {
                Text(CommonCopy.string("freshness.work_note"))
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(Spacing.l)
        .frame(width: 300, alignment: .leading)
    }
}
