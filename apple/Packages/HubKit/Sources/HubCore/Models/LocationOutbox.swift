import Foundation

/// What the iPhone still has to tell the hub about where it is (docs/hub-api.md §15), kept on
/// the device: a report that fails (the Wi-Fi dropping as the user leaves home, the hub
/// restarting) is sent again at the next chance instead of being lost.
///
/// It also keeps, per zone, whether the iPhone was last inside it, so a crossing is derived
/// from iOS's region states rather than its enter and exit callbacks alone, and the newest
/// position the hub took, so the cached, older fix iOS hands out when monitoring starts is
/// never sent again.
///
/// Visits (iOS's arrivals and departures) wait in a queue of their own: iOS hands them late,
/// after newer positions, and each is kept on the hub's history whatever its time. `sources`
/// is what the hub said it takes (`GET /location/zones`): a report leaves as a hub without
/// regular tracking reads it.
public struct LocationOutbox: Codable, Hashable, Sendable {
    /// The newest position not sent yet; a newer one replaces it.
    public private(set) var fix: LocationFix?
    /// The zone crossings not sent yet, oldest first.
    public private(set) var transitions: [ZoneTransitionIn] = []
    /// The visits not sent yet, oldest first.
    public private(set) var visits: [LocationFix] = []
    /// When the newest position the hub took was recorded.
    public private(set) var sentFixAt: Date?
    /// Inside (`true`) or outside each zone, as last seen.
    public private(set) var inside: [String: Bool] = [:]
    /// The sources the hub takes; nil until it said (an older hub never does).
    public var sources: Set<String>?

    /// iOS monitors 20 regions at most; a few crossings each is plenty to catch up.
    public static let maxTransitions = 40
    /// A few days of arrivals and departures, offline.
    public static let maxVisits = 60

    public init() {}

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        fix = try c.decodeIfPresent(LocationFix.self, forKey: .fix)
        transitions = try c.decodeIfPresent([ZoneTransitionIn].self, forKey: .transitions) ?? []
        visits = try c.decodeIfPresent([LocationFix].self, forKey: .visits) ?? []
        sentFixAt = try c.decodeIfPresent(Date.self, forKey: .sentFixAt)
        inside = try c.decodeIfPresent([String: Bool].self, forKey: .inside) ?? [:]
        sources = try c.decodeIfPresent(Set<String>.self, forKey: .sources)
    }

    enum CodingKeys: String, CodingKey {
        case fix, transitions, visits, sentFixAt, inside, sources
    }

    public var isEmpty: Bool { fix == nil && transitions.isEmpty && visits.isEmpty }
    public var pendingCount: Int { transitions.count + visits.count + (fix == nil ? 0 : 1) }

    /// Queues a visit; the same arrival told again (once more when iOS knows the departure)
    /// replaces the one waiting.
    public mutating func visit(_ new: LocationFix) {
        if let index = visits.firstIndex(where: { $0.arrivedAt == new.arrivedAt && $0.arrivedAt != nil }) {
            visits[index] = new
        } else {
            visits.append(new)
        }
        if visits.count > Self.maxVisits { visits.removeFirst(visits.count - Self.maxVisits) }
    }

    /// Queues a position, unless one recorded at the same time or later is already queued or sent.
    @discardableResult
    public mutating func add(_ new: LocationFix) -> Bool {
        if let newest = [fix?.recordedAt, sentFixAt].compactMap { $0 }.max(), new.recordedAt <= newest {
            return false
        }
        fix = new
        return true
    }

    /// A zone's state as iOS determined it. Back: the crossing queued, or nil when the state did
    /// not change or is the first one seen for the zone (nothing crossed: the app just started
    /// watching it).
    @discardableResult
    public mutating func zone(_ id: String, inside now: Bool, at: Date, position: LocationFix?) -> ZoneTransitionIn? {
        let before = inside[id]
        inside[id] = now
        guard let before, before != now else { return nil }
        let crossing = ZoneTransitionIn(zone: id, kind: now ? .enter : .exit, at: at, position: position)
        transitions.append(crossing)
        if transitions.count > Self.maxTransitions { transitions.removeFirst(transitions.count - Self.maxTransitions) }
        return crossing
    }

    /// Forgets the zones the hub no longer names, and their unsent crossings (the hub would
    /// refuse them).
    public mutating func keepZones(_ ids: Set<String>) {
        inside = inside.filter { ids.contains($0.key) }
        transitions.removeAll { !ids.contains($0.zone) }
    }

    public enum Report: Hashable, Sendable {
        case transition(ZoneTransitionIn)
        case fix(LocationFix)
        case visit(LocationFix)
    }

    /// The next report to send: the crossings in order, the visits, then the position.
    public var next: Report? {
        if let first = transitions.first { return .transition(first) }
        if let first = visits.first { return .visit(first) }
        return fix.map(Report.fix)
    }

    /// A position as it leaves for this hub: its source one the hub takes, with whether regular
    /// tracking is on and the battery as they are now.
    public func outgoing(_ fix: LocationFix, tracking: LocationTracking?, battery: Double?) -> LocationFix {
        var sent = fix.forHub(taking: sources)
        sent.tracking = tracking
        sent.battery = battery.flatMap { (0...1).contains($0) ? $0 : nil }
        return sent
    }

    /// How sending a report ended.
    public enum Outcome: Hashable, Sendable {
        /// The hub has it.
        case sent
        /// The hub refused it for good (a `422`): sending it again would not help.
        case refused
        /// No answer, or a passing error: it stays queued.
        case failed
    }

    /// Records how a report from `next` ended: sent or refused, it leaves the queue.
    public mutating func settle(_ report: Report, _ outcome: Outcome) {
        guard outcome != .failed else { return }
        switch report {
        case .transition(let crossing):
            if let index = transitions.firstIndex(of: crossing) { transitions.remove(at: index) }
            if outcome == .sent, let position = crossing.position { markSent(position) }
        case .fix(let sent):
            if fix == sent { fix = nil }
            if outcome == .sent { markSent(sent) }
        case .visit(let sent):
            if let index = visits.firstIndex(of: sent) { visits.remove(at: index) }
        }
    }

    /// A position sent outside the queue (the answer to the hub's request for one): a queued
    /// position no newer than it is dropped, and the cached fix iOS hands later is never sent.
    public mutating func noteSent(_ position: LocationFix) {
        markSent(position)
    }

    private mutating func markSent(_ position: LocationFix) {
        let newest = max(sentFixAt ?? .distantPast, position.recordedAt)
        sentFixAt = newest
        if let fix, fix.recordedAt <= newest { self.fix = nil }
    }
}
