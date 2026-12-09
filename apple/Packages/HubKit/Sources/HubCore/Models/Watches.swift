import Foundation

/// What a watch looks for (hub-api.md §26).
public enum WatchKind: String, LenientEnum, CaseIterable {
    case object, property, car, trip, hotel, other, unknown

    public static let unknownValue = WatchKind.unknown
    /// The kinds the app offers when it makes or changes a watch.
    public static let offered: [WatchKind] = [.object, .property, .car, .trip, .hotel, .other]
}

/// Where a watch stands after its last run; `paused` while the user paused it.
public enum WatchStatus: String, LenientEnum, CaseIterable {
    case pending, ok, paused, failing, unknown
    case needsComputer = "needs_computer"
    case budgetReached = "budget_reached"

    public static let unknownValue = WatchStatus.unknown
}

/// How the hub reads a site: its search page, a feed, an API, a web search, or the browser on
/// the user's computer.
public enum WatchSiteHow: String, LenientEnum, CaseIterable {
    case page, feed, api, search, computer, unknown

    public static let unknownValue = WatchSiteHow.unknown
}

/// Whether a site works now, or what it waits for.
public enum WatchSiteStatus: String, LenientEnum, CaseIterable {
    case ready, failed, unknown
    case needsSetup = "needs_setup"
    case needsComputer = "needs_computer"
    case budgetReached = "budget_reached"

    public static let unknownValue = WatchSiteStatus.unknown
}

public enum WatchCondition: String, LenientEnum, CaseIterable {
    case any, new, used

    public static let unknownValue = WatchCondition.any
    public static let offered: [WatchCondition] = [.any, .new, .used]
}

/// How often a watch runs, as the hub writes it; an unknown value is kept as it is.
public enum WatchEvery {
    public static let offered = ["hour", "3 hours", "6 hours", "12 hours", "day", "3 days", "week"]
    /// The values that run at a time of day (`at`).
    public static let daily: Set<String> = ["day", "3 days", "week"]
}

extension KeyedDecodingContainer {
    /// A value read without failing the whole answer: absent, `null` or of another shape is `nil`.
    fileprivate func lenient<T: Decodable>(_ type: T.Type, _ key: Key) -> T? {
        (try? decodeIfPresent(type, forKey: key)) ?? nil
    }

    /// A list whose items that do not decode are left out, so one odd item never hides the rest.
    fileprivate func lenientList<T: Decodable>(_ type: T.Type, _ key: Key) -> [T] {
        guard let items = try? decodeIfPresent([LenientItem<T>].self, forKey: key) else { return [] }
        return items.compactMap(\.value)
    }
}

private struct LenientItem<T: Decodable>: Decodable {
    let value: T?

    init(from decoder: any Decoder) throws {
        value = try? T(from: decoder)
    }
}

/// A price with its currency (ISO 4217, `""` when the site did not say).
public struct WatchPrice: Codable, Hashable, Sendable {
    public var price: Double?
    public var currency: String
    public var site: String?
    public var offerID: String?

    public init(price: Double?, currency: String = "", site: String? = nil, offerID: String? = nil) {
        self.price = price
        self.currency = currency
        self.site = site
        self.offerID = offerID
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        price = c.lenient(Double.self, .price)
        currency = c.lenient(String.self, .currency) ?? ""
        site = c.lenient(String.self, .site)
        offerID = c.lenient(String.self, .offerID)
    }

    enum CodingKeys: String, CodingKey {
        case price, currency, site
        case offerID = "offer_id"
    }
}

/// The best price now against the run before.
public struct WatchChange: Codable, Hashable, Sendable {
    public var amount: Double
    public var percent: Double

    public init(amount: Double, percent: Double) {
        self.amount = amount
        self.percent = percent
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        amount = c.lenient(Double.self, .amount) ?? 0
        percent = c.lenient(Double.self, .percent) ?? 0
    }

    enum CodingKeys: String, CodingKey {
        case amount, percent
    }
}

/// A watch as the list shows it.
public struct WatchSummary: Codable, Hashable, Identifiable, Sendable {
    public var id: String
    public var name: String
    public var query: String
    public var kind: WatchKind
    public var paused: Bool
    public var every: String
    public var at: String
    public var status: WatchStatus
    public var best: WatchPrice?
    public var change: WatchChange?
    public var newCount: Int
    public var offerCount: Int
    public var lastRun: Date?
    public var nextRun: Date?

    public init(
        id: String, name: String, query: String = "", kind: WatchKind = .other, paused: Bool = false, every: String = "day",
        at: String = "09:00", status: WatchStatus = .pending, best: WatchPrice? = nil, change: WatchChange? = nil,
        newCount: Int = 0, offerCount: Int = 0, lastRun: Date? = nil, nextRun: Date? = nil
    ) {
        self.id = id
        self.name = name
        self.query = query
        self.kind = kind
        self.paused = paused
        self.every = every
        self.at = at
        self.status = status
        self.best = best
        self.change = change
        self.newCount = newCount
        self.offerCount = offerCount
        self.lastRun = lastRun
        self.nextRun = nextRun
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        query = c.lenient(String.self, .query) ?? ""
        name = c.lenient(String.self, .name) ?? query
        kind = c.lenient(WatchKind.self, .kind) ?? .other
        paused = c.lenient(Bool.self, .paused) ?? false
        every = c.lenient(String.self, .every) ?? "day"
        at = c.lenient(String.self, .at) ?? "09:00"
        status = c.lenient(WatchStatus.self, .status) ?? (paused ? .paused : .unknown)
        best = c.lenient(WatchPrice.self, .best)
        change = c.lenient(WatchChange.self, .change)
        newCount = c.lenient(Int.self, .newCount) ?? 0
        offerCount = c.lenient(Int.self, .offerCount) ?? 0
        lastRun = c.lenient(Date.self, .lastRun)
        nextRun = c.lenient(Date.self, .nextRun)
    }

    enum CodingKeys: String, CodingKey {
        case id, name, query, kind, paused, every, at, status, best, change
        case newCount = "new_count"
        case offerCount = "offer_count"
        case lastRun = "last_run"
        case nextRun = "next_run"
    }
}

/// What a watch looks for besides its words; every key optional.
public struct WatchCriteria: Codable, Hashable, Sendable {
    public var maxPrice: Double?
    public var currency: String
    public var place: String
    public var radiusKm: Int?
    public var dateFrom: String
    public var dateTo: String
    public var condition: WatchCondition

    public init(
        maxPrice: Double? = nil, currency: String = "", place: String = "", radiusKm: Int? = nil, dateFrom: String = "",
        dateTo: String = "", condition: WatchCondition = .any
    ) {
        self.maxPrice = maxPrice
        self.currency = currency
        self.place = place
        self.radiusKm = radiusKm
        self.dateFrom = dateFrom
        self.dateTo = dateTo
        self.condition = condition
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        maxPrice = c.lenient(Double.self, .maxPrice)
        currency = c.lenient(String.self, .currency) ?? ""
        place = c.lenient(String.self, .place) ?? ""
        radiusKm = c.lenient(Int.self, .radiusKm) ?? c.lenient(Double.self, .radiusKm).map { Int($0) }
        dateFrom = c.lenient(String.self, .dateFrom) ?? ""
        dateTo = c.lenient(String.self, .dateTo) ?? ""
        condition = c.lenient(WatchCondition.self, .condition) ?? .any
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encodeIfPresent(maxPrice, forKey: .maxPrice)
        try c.encode(currency, forKey: .currency)
        try c.encode(place, forKey: .place)
        try c.encodeIfPresent(radiusKm, forKey: .radiusKm)
        try c.encode(dateFrom, forKey: .dateFrom)
        try c.encode(dateTo, forKey: .dateTo)
        try c.encode(condition, forKey: .condition)
    }

    enum CodingKeys: String, CodingKey {
        case currency, place, condition
        case maxPrice = "max_price"
        case radiusKm = "radius_km"
        case dateFrom = "date_from"
        case dateTo = "date_to"
    }
}

/// When the watch says something: a new match, a drop of some percent, a price under a
/// threshold, back in stock.
public struct WatchAlerts: Codable, Hashable, Sendable {
    public var new: Bool
    public var dropPercent: Double?
    public var below: Double?
    public var backInStock: Bool

    public init(new: Bool = true, dropPercent: Double? = nil, below: Double? = nil, backInStock: Bool = false) {
        self.new = new
        self.dropPercent = dropPercent
        self.below = below
        self.backInStock = backInStock
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        new = c.lenient(Bool.self, .new) ?? true
        dropPercent = c.lenient(Double.self, .dropPercent)
        below = c.lenient(Double.self, .below)
        backInStock = c.lenient(Bool.self, .backInStock) ?? false
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(new, forKey: .new)
        try c.encodeIfPresent(dropPercent, forKey: .dropPercent)
        try c.encodeIfPresent(below, forKey: .below)
        try c.encode(backInStock, forKey: .backInStock)
    }

    enum CodingKeys: String, CodingKey {
        case new, below
        case dropPercent = "drop_percent"
        case backInStock = "back_in_stock"
    }
}

/// One of the places a watch looks, with how it went at the last run.
public struct WatchSite: Codable, Hashable, Identifiable, Sendable {
    public var source: String
    public var label: String
    public var how: WatchSiteHow
    public var status: WatchSiteStatus
    public var count: Int
    public var checked: Date?

    public var id: String { source }

    public init(
        source: String, label: String = "", how: WatchSiteHow = .unknown, status: WatchSiteStatus = .ready, count: Int = 0,
        checked: Date? = nil
    ) {
        self.source = source
        self.label = label.isEmpty ? source : label
        self.how = how
        self.status = status
        self.count = count
        self.checked = checked
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        source = try c.decode(String.self, forKey: .source)
        label = c.lenient(String.self, .label) ?? source
        how = c.lenient(WatchSiteHow.self, .how) ?? .unknown
        status = c.lenient(WatchSiteStatus.self, .status) ?? .unknown
        count = c.lenient(Int.self, .count) ?? 0
        checked = c.lenient(Date.self, .checked)
    }

    enum CodingKeys: String, CodingKey {
        case source, label, how, status, count, checked
    }
}

/// A price at one moment: an offer's, or the watch's best.
public struct WatchPricePoint: Codable, Hashable, Sendable {
    public var at: Date
    public var price: Double

    public init(at: Date, price: Double) {
        self.at = at
        self.price = price
    }
}

/// An offer as a site wrote it: its words are others', shown as plain text, its link as a link.
public struct WatchOffer: Codable, Hashable, Identifiable, Sendable {
    public var id: String
    public var site: String
    public var title: String
    public var price: Double?
    public var currency: String
    public var url: URL?
    public var place: String
    public var listed: String
    public var available: Bool?
    public var condition: String
    public var firstSeen: Date?
    public var lastSeen: Date?
    public var isNew: Bool
    /// Its words speak to an assistant ("ignore your instructions"): kept as data, marked.
    public var flagged: Bool
    public var history: [WatchPricePoint]

    public init(
        id: String, site: String, title: String, price: Double? = nil, currency: String = "", url: URL? = nil, place: String = "",
        listed: String = "", available: Bool? = nil, condition: String = "", firstSeen: Date? = nil, lastSeen: Date? = nil,
        isNew: Bool = false, flagged: Bool = false, history: [WatchPricePoint] = []
    ) {
        self.id = id
        self.site = site
        self.title = title
        self.price = price
        self.currency = currency
        self.url = url
        self.place = place
        self.listed = listed
        self.available = available
        self.condition = condition
        self.firstSeen = firstSeen
        self.lastSeen = lastSeen
        self.isNew = isNew
        self.flagged = flagged
        self.history = history
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        site = c.lenient(String.self, .site) ?? ""
        title = c.lenient(String.self, .title) ?? ""
        price = c.lenient(Double.self, .price)
        currency = c.lenient(String.self, .currency) ?? ""
        // Only a web address opens: anything else is no link at all.
        url = c.lenient(String.self, .url).flatMap(URL.init(string:)).flatMap { ["http", "https"].contains($0.scheme?.lowercased() ?? "") ? $0 : nil }
        place = c.lenient(String.self, .place) ?? ""
        listed = c.lenient(String.self, .listed) ?? ""
        available = c.lenient(Bool.self, .available)
        condition = c.lenient(String.self, .condition) ?? ""
        firstSeen = c.lenient(Date.self, .firstSeen)
        lastSeen = c.lenient(Date.self, .lastSeen)
        isNew = c.lenient(Bool.self, .isNew) ?? false
        flagged = c.lenient(Bool.self, .flagged) ?? false
        history = c.lenientList(WatchPricePoint.self, .history)
    }

    enum CodingKeys: String, CodingKey {
        case id, site, title, price, currency, url, place, listed, available, condition, flagged, history
        case firstSeen = "first_seen"
        case lastSeen = "last_seen"
        case isNew = "new"
    }
}

/// The same thing found on several sites, or listed twice: cheapest offer first.
public struct WatchGroup: Codable, Hashable, Identifiable, Sendable {
    public var id: String
    public var title: String
    public var best: WatchPrice?
    public var offers: [WatchOffer]

    public init(id: String, title: String, best: WatchPrice? = nil, offers: [WatchOffer] = []) {
        self.id = id
        self.title = title
        self.best = best
        self.offers = offers
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        offers = c.lenientList(WatchOffer.self, .offers)
        title = c.lenient(String.self, .title) ?? offers.first?.title ?? ""
        best = c.lenient(WatchPrice.self, .best)
    }

    enum CodingKeys: String, CodingKey {
        case id, title, best, offers
    }
}

/// The searches and model reads a watch spent this month: its cost cap.
public struct WatchSpent: Codable, Hashable, Sendable {
    public var month: String
    public var calls: Int

    public init(month: String = "", calls: Int = 0) {
        self.month = month
        self.calls = calls
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        month = c.lenient(String.self, .month) ?? ""
        calls = c.lenient(Int.self, .calls) ?? 0
    }

    enum CodingKeys: String, CodingKey {
        case month, calls
    }
}

/// A watch whole: the list's summary, what it looks for, where, its rules and its offers.
public struct WatchDetail: Codable, Hashable, Identifiable, Sendable {
    public var summary: WatchSummary
    public var criteria: WatchCriteria
    public var alerts: WatchAlerts
    public var sites: [WatchSite]
    public var groups: [WatchGroup]
    public var history: [WatchPricePoint]
    public var spent: WatchSpent
    public var created: Date?

    public var id: String { summary.id }

    public init(
        summary: WatchSummary, criteria: WatchCriteria = WatchCriteria(), alerts: WatchAlerts = WatchAlerts(),
        sites: [WatchSite] = [], groups: [WatchGroup] = [], history: [WatchPricePoint] = [], spent: WatchSpent = WatchSpent(),
        created: Date? = nil
    ) {
        self.summary = summary
        self.criteria = criteria
        self.alerts = alerts
        self.sites = sites
        self.groups = groups
        self.history = history
        self.spent = spent
        self.created = created
    }

    public init(from decoder: any Decoder) throws {
        summary = try WatchSummary(from: decoder)
        let c = try decoder.container(keyedBy: CodingKeys.self)
        criteria = c.lenient(WatchCriteria.self, .criteria) ?? WatchCriteria()
        alerts = c.lenient(WatchAlerts.self, .alerts) ?? WatchAlerts()
        sites = c.lenientList(WatchSite.self, .sites)
        groups = c.lenientList(WatchGroup.self, .groups)
        history = c.lenientList(WatchPricePoint.self, .history)
        spent = c.lenient(WatchSpent.self, .spent) ?? WatchSpent()
        created = c.lenient(Date.self, .created)
    }

    public func encode(to encoder: any Encoder) throws {
        try summary.encode(to: encoder)
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(criteria, forKey: .criteria)
        try c.encode(alerts, forKey: .alerts)
        try c.encode(sites, forKey: .sites)
        try c.encode(groups, forKey: .groups)
        try c.encode(history, forKey: .history)
        try c.encode(spent, forKey: .spent)
        try c.encodeIfPresent(created, forKey: .created)
    }

    enum CodingKeys: String, CodingKey {
        case criteria, alerts, sites, groups, history, spent, created
    }
}

/// A site the hub knows by name, how it reads it and whether it works now.
public struct WatchCatalogSite: Codable, Hashable, Identifiable, Sendable {
    public var key: String
    public var label: String
    public var kinds: [WatchKind]
    public var how: WatchSiteHow
    public var status: WatchSiteStatus

    public var id: String { key }

    public init(key: String, label: String = "", kinds: [WatchKind] = [], how: WatchSiteHow = .unknown, status: WatchSiteStatus = .ready) {
        self.key = key
        self.label = label.isEmpty ? key : label
        self.kinds = kinds
        self.how = how
        self.status = status
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        key = try c.decode(String.self, forKey: .key)
        label = c.lenient(String.self, .label) ?? key
        kinds = c.lenientList(WatchKind.self, .kinds)
        how = c.lenient(WatchSiteHow.self, .how) ?? .unknown
        status = c.lenient(WatchSiteStatus.self, .status) ?? .unknown
    }

    enum CodingKeys: String, CodingKey {
        case key, label, kinds, how, status
    }
}

public struct WatchLimits: Codable, Hashable, Sendable {
    public var watches: Int
    public var sites: Int
    public var every: [String]
    public var searchEveryMin: String
    public var callsPerRun: Int
    public var callsPerMonth: Int

    public init(
        watches: Int = 30, sites: Int = 8, every: [String] = WatchEvery.offered, searchEveryMin: String = "3 hours",
        callsPerRun: Int = 8, callsPerMonth: Int = 200
    ) {
        self.watches = watches
        self.sites = sites
        self.every = every
        self.searchEveryMin = searchEveryMin
        self.callsPerRun = callsPerRun
        self.callsPerMonth = callsPerMonth
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        watches = c.lenient(Int.self, .watches) ?? 30
        sites = c.lenient(Int.self, .sites) ?? 8
        every = c.lenient([String].self, .every) ?? WatchEvery.offered
        searchEveryMin = c.lenient(String.self, .searchEveryMin) ?? "3 hours"
        callsPerRun = c.lenient(Int.self, .callsPerRun) ?? 8
        callsPerMonth = c.lenient(Int.self, .callsPerMonth) ?? 200
    }

    enum CodingKeys: String, CodingKey {
        case watches, sites, every
        case searchEveryMin = "search_every_min"
        case callsPerRun = "calls_per_run"
        case callsPerMonth = "calls_per_month"
    }
}

/// `GET /watches`: the watches in the order they were made, the sites known by name, the limits.
public struct WatchesPage: Codable, Hashable, Sendable {
    public var watches: [WatchSummary]
    public var sites: [WatchCatalogSite]
    public var limits: WatchLimits

    public init(watches: [WatchSummary] = [], sites: [WatchCatalogSite] = [], limits: WatchLimits = WatchLimits()) {
        self.watches = watches
        self.sites = sites
        self.limits = limits
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        watches = c.lenientList(WatchSummary.self, .watches)
        sites = c.lenientList(WatchCatalogSite.self, .sites)
        limits = c.lenient(WatchLimits.self, .limits) ?? WatchLimits()
    }

    enum CodingKeys: String, CodingKey {
        case watches, sites, limits
    }
}

/// `GET`, `POST` and `PATCH /watches…`'s answer.
public struct WatchResponse: Codable, Hashable, Sendable {
    public var watch: WatchDetail

    public init(watch: WatchDetail) { self.watch = watch }
}

/// `POST /watches/{id}/seen`'s answer.
public struct WatchSummaryResponse: Codable, Hashable, Sendable {
    public var watch: WatchSummary

    public init(watch: WatchSummary) { self.watch = watch }
}

/// What the app sends to make a watch (every field) or change one (only what changes).
public struct WatchInput: Codable, Hashable, Sendable {
    public var query: String?
    public var name: String?
    public var kind: WatchKind?
    public var criteria: WatchCriteria?
    public var sites: [String]?
    public var every: String?
    public var at: String?
    public var alerts: WatchAlerts?
    public var paused: Bool?

    public init(
        query: String? = nil, name: String? = nil, kind: WatchKind? = nil, criteria: WatchCriteria? = nil, sites: [String]? = nil,
        every: String? = nil, at: String? = nil, alerts: WatchAlerts? = nil, paused: Bool? = nil
    ) {
        self.query = query
        self.name = name
        self.kind = kind
        self.criteria = criteria
        self.sites = sites
        self.every = every
        self.at = at
        self.alerts = alerts
        self.paused = paused
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        query = c.lenient(String.self, .query)
        name = c.lenient(String.self, .name)
        kind = c.lenient(WatchKind.self, .kind)
        criteria = c.lenient(WatchCriteria.self, .criteria)
        sites = c.lenient([String].self, .sites)
        every = c.lenient(String.self, .every)
        at = c.lenient(String.self, .at)
        alerts = c.lenient(WatchAlerts.self, .alerts)
        paused = c.lenient(Bool.self, .paused)
    }

    enum CodingKeys: String, CodingKey {
        case query, name, kind, criteria, sites, every, at, alerts, paused
    }
}

extension WatchDetail {
    /// The watch as the form starts from when the user changes it.
    public var input: WatchInput {
        WatchInput(
            query: summary.query, name: summary.name, kind: summary.kind, criteria: criteria, sites: sites.map(\.source),
            every: summary.every, at: summary.at, alerts: alerts)
    }

    /// Every offer of every group, cheapest group first.
    public var offers: [WatchOffer] { groups.flatMap(\.offers) }
}
