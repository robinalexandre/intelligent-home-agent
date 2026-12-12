import Foundation
import HubAPI
import HubCore

/// Sends what the app read from Apple Health to the paired hub, and to nothing else (hub-api.md
/// §32). A sample is kept by the hub under its id, so a batch sent twice, after a failure
/// half-way or from a second device, changes nothing: the caller moves its anchor only once
/// `upload` returned.
public actor HealthUploader {
    private let client: any HubClientProtocol
    private var batchSize = HealthPage.defaultBatch

    public init(client: any HubClientProtocol) {
        self.client = client
    }

    /// What the hub takes; `nil` when it does not serve Apple Health (an older hub, or the
    /// feature turned off): the app then offers nothing.
    public func page() async throws(APIError) -> HealthPage? {
        do {
            let page = try await client.send(Routes.Health.page())
            batchSize = page.maxBatch
            return page
        } catch .notFound {
            return nil
        }
    }

    /// The samples in batches, oldest first, one sample once (the last of an id wins). The first
    /// failure stops it: what was stored stays stored, and the whole set is sent again next time.
    public func upload(_ samples: [HealthSample]) async throws(APIError) {
        for batch in Self.batches(samples, size: batchSize) {
            _ = try await client.send(Routes.Health.samples(HealthSampleBatch(samples: batch)))
        }
    }

    /// Samples the person deleted in Health.
    public func delete(ids: [String]) async throws(APIError) {
        for chunk in Self.chunks(ids, size: batchSize) {
            _ = try await client.send(Routes.Health.deleted(HealthDeleted(ids: chunk)))
        }
    }

    /// The person turned these types off (none named: everything): the hub forgets what it holds.
    public func forget(_ types: [HealthDataType] = []) async throws(APIError) {
        do {
            _ = try await client.send(Routes.Health.forget(types))
        } catch .notFound {
            return
        }
    }

    static func batches(_ samples: [HealthSample], size: Int) -> [[HealthSample]] {
        var latest: [String: HealthSample] = [:]
        for sample in samples { latest[sample.id] = sample }
        let ordered = latest.values.sorted { ($0.start, $0.id) < ($1.start, $1.id) }
        return chunks(ordered, size: size)
    }

    static func chunks<T>(_ items: [T], size: Int) -> [[T]] {
        let size = max(size, 1)
        return stride(from: 0, to: items.count, by: size).map { Array(items[$0..<min($0 + size, items.count)]) }
    }
}
