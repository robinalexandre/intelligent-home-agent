import CoreGraphics
import Testing
@testable import HubDesign

@Suite("End of a scrolling conversation")
struct ScrollEndTests {
    /// An 874 pt screen over 10,305 pt of messages, with 153 pt of composer and tab bar.
    private let end = ScrollEnd(offset: 9_584, length: 10_458, visibleEnd: 10_458)

    private func reading(offset: CGFloat, length: CGFloat = 10_458) -> ScrollEnd {
        ScrollEnd(offset: offset, length: length, visibleEnd: offset + 874)
    }

    @Test("The end is reached within a few points of the bottom")
    func reachesTheEnd() {
        #expect(reading(offset: 9_584).isReached)
        #expect(reading(offset: 9_540).isReached)
        #expect(!reading(offset: 9_500).isReached)
    }

    @Test("Scrolling up leaves the end, coming back reaches it")
    func leavesAndReturns() {
        let up = reading(offset: 9_000)
        #expect(up.step(from: end, atEnd: true, byHand: true) == .left)
        #expect(up.step(from: end, atEnd: true, byHand: false) == .left)
        #expect(end.step(from: up, atEnd: false, byHand: true) == .reached)
    }

    @Test("What arrives under a reader at the end never moves them off it")
    func growthStaysAtTheEnd() {
        let grown = reading(offset: 9_584, length: 12_000)
        #expect(grown.step(from: end, atEnd: true, byHand: false) == .outgrown)
        #expect(grown.step(from: end, atEnd: true, byHand: true) == .left)
    }

    @Test("What arrives under a reader who is up leaves them there")
    func growthWhileUp() {
        let up = reading(offset: 5_000)
        let grown = reading(offset: 5_000, length: 12_000)
        #expect(grown.step(from: up, atEnd: false, byHand: false) == .unchanged)
    }

    @Test("A scroll on its way down does not leave the end")
    func followingDown() {
        let start = reading(offset: 9_584, length: 12_000)
        let halfway = reading(offset: 10_500, length: 12_000)
        #expect(halfway.step(from: start, atEnd: true, byHand: false) == .unchanged)
    }
}
