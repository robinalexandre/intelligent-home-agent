import SwiftUI

/// The round button of a scrolling conversation that brings the reader back to its newest
/// message, with the count of what arrived below. The caller shows it only away from the end.
public struct JumpToBottomButton: View {
    let unread: Int
    let action: () -> Void

    public init(unread: Int, action: @escaping () -> Void) {
        self.unread = unread
        self.action = action
    }

    public var body: some View {
        Button(action: action) {
            Image(systemName: "arrow.down")
                .font(.body.weight(.semibold))
                .foregroundStyle(Color.hub.tint)
                .frame(width: HubSize.touchTarget, height: HubSize.touchTarget)
                .background(.regularMaterial, in: .circle)
                .overlay(alignment: .topTrailing) {
                    if unread > 0 {
                        Text(unread > 99 ? "99+" : "\(unread)")
                            .font(.hub.meta.weight(.semibold))
                            .foregroundStyle(.white)
                            .padding(.horizontal, Spacing.xs)
                            .frame(minWidth: 18, minHeight: 18)
                            .background(Color.hub.tint, in: .capsule)
                            .offset(x: Spacing.xs, y: -Spacing.xs)
                            .accessibilityHidden(true)
                    }
                }
                .hubFloatingShadow()
        }
        .buttonStyle(.plain)
        .contentShape(.circle)
        .accessibilityLabel(CommonCopy.jumpToLatest)
    }
}
