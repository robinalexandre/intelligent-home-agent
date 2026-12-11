import SwiftUI

/// How far a scrolling conversation is from its end, read from a scroll view's geometry.
public struct ScrollEnd: Equatable, Sendable {
    /// What a change of geometry means for a reader who was, or was not, at the end.
    public enum Step: Sendable {
        case reached
        case left
        /// The content or the keyboard grew under a reader at the end, who stays there.
        case outgrown
        case unchanged
    }

    static let tolerance: CGFloat = 48

    var offset: CGFloat
    var length: CGFloat
    var visibleEnd: CGFloat

    init(offset: CGFloat, length: CGFloat, visibleEnd: CGFloat) {
        self.offset = offset
        self.length = length
        self.visibleEnd = visibleEnd
    }

    /// `containerSize` leaves the insets out (bars, composer, keyboard) and the offset counts
    /// them: only `visibleRect` compares with the content and its bottom inset.
    public init(_ geometry: ScrollGeometry) {
        self.init(
            offset: geometry.contentOffset.y,
            length: geometry.contentSize.height + geometry.contentInsets.bottom,
            visibleEnd: geometry.visibleRect.maxY)
    }

    public var isReached: Bool { length - visibleEnd <= Self.tolerance }

    public func step(from old: ScrollEnd, atEnd: Bool, byHand: Bool) -> Step {
        if isReached { return .reached }
        guard atEnd else { return .unchanged }
        if byHand || offset < old.offset - 0.5 { return .left }
        return length > old.length ? .outgrown : .unchanged
    }
}
