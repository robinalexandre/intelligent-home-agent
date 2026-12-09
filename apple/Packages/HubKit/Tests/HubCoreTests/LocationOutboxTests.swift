import Foundation
import HubCore
import Testing

private let morning = Date(timeIntervalSince1970: 1_796_357_460)  // 2026-12-04T04:11:00Z
private let afternoon = morning.addingTimeInterval(13 * 3600)

private func fix(_ at: Date, source: LocationSource = .significant) -> LocationFix {
    LocationFix(latitude: 48.85, longitude: 2.35, accuracyM: 65, recordedAt: at, source: source)
}

@Test func aFailedPositionStaysQueuedUntilTheHubTakesIt() throws {
    var outbox = LocationOutbox()
    let queued = outbox.add(fix(afternoon))
    #expect(queued)
    let report = try #require(outbox.next)
    outbox.settle(report, .failed)
    #expect(outbox.next == report && outbox.pendingCount == 1)
    outbox.settle(report, .sent)
    #expect(outbox.isEmpty && outbox.sentFixAt == afternoon)
}

@Test func theCachedFixIOSHandsOutAgainIsNeverSentTwice() {
    var outbox = LocationOutbox()
    outbox.add(fix(afternoon))
    outbox.settle(.fix(fix(afternoon)), .sent)
    // startMonitoringSignificantLocationChanges delivers the last known fix first.
    let cachedQueued = outbox.add(fix(morning))
    #expect(!cachedQueued)
    let sameQueued = outbox.add(fix(afternoon))
    #expect(!sameQueued)
    #expect(outbox.isEmpty)
    // A newer queued fix replaces an older one not sent yet.
    outbox.add(fix(afternoon.addingTimeInterval(60)))
    let olderQueued = outbox.add(fix(afternoon.addingTimeInterval(30)))
    #expect(!olderQueued)
    outbox.add(fix(afternoon.addingTimeInterval(120)))
    #expect(outbox.fix?.recordedAt == afternoon.addingTimeInterval(120) && outbox.pendingCount == 1)
}

@Test func theAnswerToTheHubsRequestCarriesItsIDAndCountsAsSent() throws {
    var answer = fix(afternoon, source: .manual)
    answer.request = "loc_3f9a"
    let sent = try #require(JSONSerialization.jsonObject(with: HubJSON.encoder().encode(answer)) as? [String: Any])
    #expect(sent["request"] as? String == "loc_3f9a")
    let plain = try #require(JSONSerialization.jsonObject(with: HubJSON.encoder().encode(fix(afternoon))) as? [String: Any])
    #expect(plain["request"] == nil)

    var outbox = LocationOutbox()
    outbox.add(fix(afternoon.addingTimeInterval(-60)))
    outbox.noteSent(answer)
    #expect(outbox.isEmpty && outbox.sentFixAt == afternoon)
    let cachedQueued = outbox.add(fix(afternoon))
    #expect(!cachedQueued)
}

@Test func crossingsComeFromStateChangesNotFromTheFirstStateSeen() {
    var outbox = LocationOutbox()
    // Watching starts at home: nothing crossed, nothing sent.
    let firstSeen = outbox.zone("home", inside: true, at: morning, position: nil)
    #expect(firstSeen == nil)
    // iOS reports the same state again (a re-registered region, a duplicate callback).
    let sameAgain = outbox.zone("home", inside: true, at: morning, position: nil)
    #expect(sameAgain == nil)
    let left = outbox.zone("home", inside: false, at: afternoon, position: fix(afternoon, source: .region))
    #expect(left?.kind == .exit && left?.zone == "home")
    let exitAgain = outbox.zone("home", inside: false, at: afternoon, position: nil)
    #expect(exitAgain == nil)
    #expect(outbox.pendingCount == 1)
}

@Test func crossingsGoFirstInOrderThenThePosition() {
    var outbox = LocationOutbox()
    outbox.zone("home", inside: true, at: morning, position: nil)
    outbox.zone("spot", inside: false, at: morning, position: nil)
    outbox.add(fix(afternoon.addingTimeInterval(600)))
    let exit = outbox.zone("home", inside: false, at: afternoon, position: fix(afternoon, source: .region))!
    let enter = outbox.zone("spot", inside: true, at: afternoon.addingTimeInterval(300), position: nil)!
    #expect(outbox.next == .transition(exit))
    outbox.settle(.transition(exit), .sent)
    #expect(outbox.next == .transition(enter))
    outbox.settle(.transition(enter), .refused)
    #expect(outbox.next == .fix(fix(afternoon.addingTimeInterval(600))))
    #expect(outbox.sentFixAt == afternoon)
}

@Test func aRegionPositionSentWithACrossingDropsAnOlderQueuedFix() {
    var outbox = LocationOutbox()
    outbox.zone("home", inside: true, at: morning, position: nil)
    outbox.add(fix(morning))
    let exit = outbox.zone("home", inside: false, at: afternoon, position: fix(afternoon, source: .region))!
    outbox.settle(.transition(exit), .sent)
    #expect(outbox.isEmpty)
}

@Test func zonesTheHubDroppedAreForgotten() {
    var outbox = LocationOutbox()
    outbox.zone("old-spot", inside: true, at: morning, position: nil)
    outbox.zone("old-spot", inside: false, at: afternoon, position: nil)
    outbox.zone("home", inside: true, at: morning, position: nil)
    outbox.keepZones(["home"])
    #expect(outbox.isEmpty && outbox.inside == ["home": true])
}

@Test func theOutboxSurvivesARelaunch() throws {
    var outbox = LocationOutbox()
    outbox.zone("home", inside: true, at: morning, position: nil)
    outbox.zone("home", inside: false, at: afternoon, position: fix(afternoon, source: .region))
    outbox.add(fix(afternoon.addingTimeInterval(60)))
    let data = try JSONEncoder().encode(outbox)
    #expect(try JSONDecoder().decode(LocationOutbox.self, from: data) == outbox)
}

@Test func theQueueKeepsTheLatestCrossingsOnly() {
    var outbox = LocationOutbox()
    outbox.zone("home", inside: true, at: morning, position: nil)
    for minute in 1...(LocationOutbox.maxTransitions + 5) {
        outbox.zone("home", inside: minute.isMultiple(of: 2), at: morning.addingTimeInterval(Double(minute) * 60), position: nil)
    }
    #expect(outbox.transitions.count == LocationOutbox.maxTransitions)
    #expect(outbox.transitions.last?.at == morning.addingTimeInterval(Double(LocationOutbox.maxTransitions + 5) * 60))
}

private func visit(arrived: Date, departed: Date? = nil) -> LocationFix {
    LocationFix(
        latitude: 48.86, longitude: 2.34, accuracyM: 40, recordedAt: departed ?? arrived, source: .visit,
        arrivedAt: arrived, departedAt: departed)
}

@Test func aVisitHandedLateIsSentAllTheSame() throws {
    var outbox = LocationOutbox()
    outbox.add(fix(afternoon, source: .continuous))
    outbox.settle(.fix(fix(afternoon, source: .continuous)), .sent)
    // iOS tells the visit after newer positions went: it still leaves, on its own queue.
    outbox.visit(visit(arrived: morning))
    #expect(outbox.pendingCount == 1)
    // The same arrival with its departure replaces the one waiting.
    outbox.visit(visit(arrived: morning, departed: morning.addingTimeInterval(3600)))
    #expect(outbox.visits.count == 1 && outbox.visits[0].departedAt != nil)
    outbox.add(fix(afternoon.addingTimeInterval(60)))
    let report = try #require(outbox.next)
    guard case .visit = report else { Issue.record("the visit goes before the position"); return }
    outbox.settle(report, .failed)
    #expect(outbox.pendingCount == 2)
    outbox.settle(report, .sent)
    #expect(outbox.visits.isEmpty && outbox.next == .fix(fix(afternoon.addingTimeInterval(60))))
}

@Test func theVisitQueueKeepsTheLatestOnly() {
    var outbox = LocationOutbox()
    for hour in 0..<(LocationOutbox.maxVisits + 3) {
        outbox.visit(visit(arrived: morning.addingTimeInterval(Double(hour) * 3600)))
    }
    #expect(outbox.visits.count == LocationOutbox.maxVisits)
    #expect(outbox.visits.first?.arrivedAt == morning.addingTimeInterval(3 * 3600))
}

@Test func aReportLeavesAsTheHubReadsIt() {
    var outbox = LocationOutbox()
    let arrived = visit(arrived: morning, departed: afternoon)
    // An older hub said nothing: the sources it takes are the first three.
    let plain = outbox.outgoing(arrived, tracking: .regular, battery: 0.42)
    #expect(plain.source == .significant && plain.arrivedAt == nil && plain.recordedAt == afternoon)
    #expect(plain.tracking == .regular && plain.battery == 0.42)
    outbox.sources = ["significant", "region", "manual", "continuous", "visit"]
    let kept = outbox.outgoing(arrived, tracking: .light, battery: -1)
    #expect(kept.source == .visit && kept.arrivedAt == morning && kept.departedAt == afternoon)
    #expect(kept.tracking == .light && kept.battery == nil)
    outbox.sources = ["significant", "region", "manual"]
    #expect(outbox.outgoing(fix(morning, source: .continuous), tracking: nil, battery: nil).source == .significant)
    #expect(outbox.outgoing(fix(morning, source: .manual), tracking: nil, battery: nil).source == .manual)
}

@Test func anOutboxSavedByAnOlderAppStillOpens() throws {
    let saved = #"{"transitions":[],"inside":{"home":true},"sentFixAt":800000000}"#
    let outbox = try JSONDecoder().decode(LocationOutbox.self, from: Data(saved.utf8))
    #expect(outbox.inside == ["home": true] && outbox.visits.isEmpty && outbox.sources == nil)
    var again = outbox
    again.visit(visit(arrived: morning))
    again.sources = ["visit"]
    #expect(try JSONDecoder().decode(LocationOutbox.self, from: JSONEncoder().encode(again)) == again)
}
