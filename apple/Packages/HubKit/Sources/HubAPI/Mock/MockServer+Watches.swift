import Foundation
import HubCore

// The Watches screen (§26): the hub's checks on what is sent, and a new watch pending its first look.
extension MockServer {
    func watchesRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, Self.shape(parts, words: ["watches", "seen"])) {
        case ("GET", "watches"):
            return .json(WatchesPage(watches: db.watches.map(\.summary), sites: db.watchSites, limits: db.watchLimits))

        case ("POST", "watches"):
            let input = try request.decode(WatchInput.self)
            guard db.watches.count < db.watchLimits.watches else {
                throw .server(status: 409, code: "too_many", detail: "30 watches at most: delete one first.")
            }
            var watch = WatchDetail(
                summary: WatchSummary(id: "w_\(db.nextHex(8))", name: "", nextRun: db.clock.now),
                spent: WatchSpent(month: String(Instant.format(db.clock.now).prefix(7))), created: db.clock.now)
            try Self.apply(input, to: &watch, creating: true)
            db.watches.append(watch)
            return .json(WatchResponse(watch: watch), status: 201)

        case ("GET", "watches/*"):
            guard let watch = db.watches.first(where: { $0.id == parts[1] }) else { throw .notFound }
            return .json(WatchResponse(watch: watch))

        case ("PATCH", "watches/*"):
            guard let index = db.watches.firstIndex(where: { $0.id == parts[1] }) else { throw .notFound }
            let input = try request.decode(WatchInput.self)
            var watch = db.watches[index]
            try Self.apply(input, to: &watch, creating: false)
            if let paused = input.paused {
                watch.summary.paused = paused
                watch.summary.status = paused ? .paused : (watch.summary.lastRun == nil ? .pending : .ok)
                watch.summary.nextRun = paused ? nil : db.clock.now.addingTimeInterval(3600)
            }
            db.watches[index] = watch
            return .json(WatchResponse(watch: watch))

        case ("DELETE", "watches/*"):
            db.watches.removeAll { $0.id == parts[1] }
            return .noContent

        case ("POST", "watches/*/seen"):
            guard let index = db.watches.firstIndex(where: { $0.id == parts[1] }) else { throw .notFound }
            db.watches[index].summary.newCount = 0
            for group in db.watches[index].groups.indices {
                for offer in db.watches[index].groups[group].offers.indices {
                    db.watches[index].groups[group].offers[offer].isNew = false
                }
            }
            return .json(WatchSummaryResponse(watch: db.watches[index].summary))

        default:
            throw .notFound
        }
    }

    /// The fields sent, checked as `watches.spec_from` checks them; a new watch needs its query.
    private static func apply(_ input: WatchInput, to watch: inout WatchDetail, creating: Bool) throws(APIError) {
        if let query = input.query?.trimmingCharacters(in: .whitespacesAndNewlines) {
            guard !query.isEmpty else { throw .invalid(field: "query", detail: "query is required: what to look for.") }
            guard query.count <= 200 else { throw .invalid(field: "query", detail: "query is too long (at most 200 characters).") }
            watch.summary.query = query
        } else if creating {
            throw .invalid(field: "query", detail: "query is required: what to look for.")
        }
        if let name = input.name?.trimmingCharacters(in: .whitespacesAndNewlines), !name.isEmpty {
            guard name.count <= 80 else { throw .invalid(field: "name", detail: "name is too long (at most 80 characters).") }
            watch.summary.name = name
        } else if creating || input.name != nil {
            watch.summary.name = String(watch.summary.query.prefix(80))
        }
        if let kind = input.kind {
            guard kind != .unknown else { throw .invalid(field: "kind", detail: "kind is not one the hub knows.") }
            watch.summary.kind = kind
        }
        if let every = input.every {
            guard WatchEvery.offered.contains(every) else { throw .invalid(field: "every", detail: "every is not one the hub knows.") }
            watch.summary.every = every
        }
        if let at = input.at { watch.summary.at = at }
        if let criteria = input.criteria {
            if let from = criteria.dateFrom.nilIfEmpty, let to = criteria.dateTo.nilIfEmpty, to < from {
                throw .invalid(field: "criteria", detail: "date_to comes before date_from.")
            }
            watch.criteria = criteria
        }
        if let alerts = input.alerts { watch.alerts = alerts }
        if let sites = input.sites {
            guard (1...8).contains(sites.count) else { throw .invalid(field: "sites", detail: "sites is a list of 1 to 8 sites.") }
            watch.sites = sites.map { source in
                watch.sites.first { $0.source == source } ?? WatchSite(source: source, label: source == "any" ? "any" : source)
            }
            let searches = sites.contains { $0 == "any" || ($0.contains(".") && !$0.contains("/")) }
            if searches, ["hour"].contains(watch.summary.every) {
                throw .invalid(field: "every", detail: "A watch that searches the web runs every 3 hours at most.")
            }
        }
    }
}

extension String {
    fileprivate var nilIfEmpty: String? { isEmpty ? nil : self }
}
