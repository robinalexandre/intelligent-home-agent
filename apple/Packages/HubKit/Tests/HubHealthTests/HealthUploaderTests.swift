import Foundation
import HubCore
import Testing

@testable import HubAPI
@testable import HubHealth

/// A client that records what is sent to it and answers like a hub that serves Apple Health.
private actor Recorder {
    var sent: [(method: String, path: String, query: [QueryItem], body: Data?)] = []
    var failAfter: Int?
    var missing = false

    func record(_ endpoint: RequestDescriptor) throws(APIError) {
        if missing { throw .notFound }
        if let failAfter, sent.count >= failAfter { throw .server(status: 503, code: nil, detail: nil) }
        sent.append((endpoint.method.rawValue, endpoint.path, endpoint.query, endpoint.body))
    }

    func failAfter(_ count: Int) { failAfter = count }
    func missing(_ value: Bool) { missing = value }
}

private struct StubClient: HubClientProtocol {
    let recorder = Recorder()

    func send<Response: Sendable>(_ endpoint: Endpoint<Response>) async throws(APIError) -> Response {
        try await recorder.record(endpoint.descriptor)
        let body: String =
            switch endpoint.path {
            case "/health": #"{"types": ["steps", "sleep", "future_type"], "max_batch": 2, "held": {"steps": {"samples": 3, "latest_end": "2026-12-10T10:00:00Z"}}}"#
            case "/health/samples": #"{"stored": 1}"#
            case "/health/deleted": #"{"deleted": 1}"#
            default: "{}"
            }
        do { return try endpoint.decodeResponse(Data(body.utf8)) } catch { throw .invalid(field: nil, detail: "\(error)") }
    }

    func fetch<Response: Sendable>(_ endpoint: Endpoint<Response>, ifNoneMatch etag: String?) async throws(APIError) -> Fetched<Response> {
        .modified(try await send(endpoint), etag: nil, body: Data())
    }

    func perform(_ request: RequestDescriptor) async throws(APIError) -> RawResponse {
        throw .notFound
    }
}

private func steps(_ index: Int, id: String? = nil) -> HealthSample {
    let start = Date(timeIntervalSince1970: 1_765_526_400 + Double(index) * 3600)
    return HealthSample(
        id: id ?? HealthDataType.hourlyID(.steps, hourStart: start), type: .steps, start: start,
        end: start.addingTimeInterval(3600), value: Double(100 + index))
}

@Suite("What the app sends the hub from Apple Health")
struct HealthUploaderTests {
    @Test("A sample goes as the hub takes it: figures and moments only, instants in Z, no device or source")
    func wireFormat() throws {
        let sample = HealthSample(
            id: "ABC", type: .workout, start: Date(timeIntervalSince1970: 1_765_526_400),
            end: Date(timeIntervalSince1970: 1_765_528_800), sport: "run", caloriesKcal: 310, distanceKm: 5.2,
            heartRateAvgBpm: 148)
        let data = try HubJSON.encode(HealthSampleBatch(samples: [sample]))
        let json = try #require(try JSONSerialization.jsonObject(with: data) as? [String: [[String: Any]]])
        let sent = try #require(json["samples"]?.first)
        #expect(
            Set(sent.keys) == ["id", "type", "start", "end", "sport", "calories_kcal", "distance_km", "heart_rate_avg_bpm"])
        #expect(sent["type"] as? String == "workout")
        #expect(sent["start"] as? String == "2025-12-12T08:00:00Z")
        #expect(sent["end"] as? String == "2025-12-12T08:40:00Z")
    }

    @Test("An hour has the same id whenever it is read, and a type its own")
    func hourlyIDs() {
        let hour = Date(timeIntervalSince1970: 1_765_526_400)
        #expect(HealthDataType.hourlyID(.steps, hourStart: hour) == "hour:steps:1765526400")
        #expect(HealthDataType.hourlyID(.activeEnergy, hourStart: hour) == "hour:active_energy:1765526400")
        #expect(HealthDataType.allCases.filter(\.isHourly) == [.steps, .heartRate, .activeEnergy])
    }

    @Test("Samples go in batches the hub allows, oldest first, an id once")
    func batches() async throws {
        let client = StubClient()
        let uploader = HealthUploader(client: client)
        let page = try await uploader.page()
        #expect(page?.maxBatch == 2)
        try await uploader.upload([steps(3), steps(1), steps(2), steps(1, id: steps(1).id)])
        let sent = await client.recorder.sent
        #expect(sent.map(\.path) == ["/health", "/health/samples", "/health/samples"])
        let first = try #require(sent[1].body)
        let ids = try JSONDecoder().decode(Batch.self, from: first).samples.map(\.id)
        #expect(ids == [steps(1).id, steps(2).id])
        #expect(try JSONDecoder().decode(Batch.self, from: try #require(sent[2].body)).samples.count == 1)
    }

    @Test("A failure stops the upload: what comes after is not sent, the caller keeps its place")
    func failure() async throws {
        let client = StubClient()
        let uploader = HealthUploader(client: client)
        _ = try await uploader.page()
        await client.recorder.failAfter(2)
        await #expect(throws: APIError.self) { try await uploader.upload((0..<6).map { steps($0) }) }
        #expect(await client.recorder.sent.count == 2)
    }

    @Test("What the hub lists that the app does not know is left out; an older hub says not found")
    func page() async throws {
        let client = StubClient()
        let uploader = HealthUploader(client: client)
        #expect(try await uploader.page()?.offered == [.steps, .sleep])
        #expect(try await uploader.page()?.held == ["steps": 3])
        await client.recorder.missing(true)
        #expect(try await uploader.page() == nil)
        try await uploader.forget([.steps])
    }

    @Test("Forgetting names the types, or none for all of them; deletions are sent in chunks")
    func forgetAndDelete() async throws {
        let client = StubClient()
        let uploader = HealthUploader(client: client)
        try await uploader.forget([.steps, .activeEnergy])
        try await uploader.forget()
        try await uploader.delete(ids: ["a", "b", "c"])
        let sent = await client.recorder.sent
        #expect(sent[0].method == "DELETE" && sent[0].query == [QueryItem("types", "steps,active_energy")])
        #expect(sent[1].method == "DELETE" && sent[1].query.isEmpty)
        #expect(sent[2].path == "/health/deleted")
    }

    @Test("The hub's feature is named apple_health and found by its root path")
    func feature() {
        #expect(HubFeature(rawValue: "apple_health") == .appleHealth)
        #expect(HubFeature(rootPath: "/health") == .appleHealth)
    }

    private struct Batch: Decodable {
        struct Item: Decodable { var id: String }
        var samples: [Item]
    }
}

@Suite("Opening Santé by itself, once per hub")
struct HealthOnboardingTests {
    private func onboarding() -> HealthOnboarding {
        HealthOnboarding(defaults: UserDefaults(suiteName: "health-onboarding-\(UUID().uuidString)")!)
    }

    @Test("Offered once for a hub that serves Health, never again, and again for another hub")
    func once() {
        let o = onboarding()
        #expect(o.shouldOffer(host: "hub.example.com", offered: true, blocked: false))
        o.markOffered(host: "hub.example.com")
        #expect(!o.shouldOffer(host: "hub.example.com", offered: true, blocked: false))
        #expect(o.shouldOffer(host: "other.example.com", offered: true, blocked: false))
    }

    @Test("Not in the demo or without the feature, and not over another screen: it waits")
    func conditions() {
        let o = onboarding()
        #expect(!o.shouldOffer(host: "hub.example.com", offered: false, blocked: false))
        #expect(!o.shouldOffer(host: "hub.example.com", offered: true, blocked: true))
        #expect(!o.shouldOffer(host: "", offered: true, blocked: false))
        #expect(o.shouldOffer(host: "hub.example.com", offered: true, blocked: false))
    }
}

@Suite("What the app remembers of the sync, on this device")
struct HealthSyncStateTests {
    private func state() -> HealthSyncState {
        let name = "health-tests-\(UUID().uuidString)"
        return HealthSyncState(defaults: UserDefaults(suiteName: name)!)
    }

    @Test("Ticked types are remembered, and unticking one forgets how far it was read")
    func enabled() {
        let state = state()
        #expect(state.enabled.isEmpty)
        state.set(.sleep, enabled: true)
        state.set(.steps, enabled: true)
        state.setLastRead(Date(), for: .steps)
        state.setAnchor(Data([1]), for: .sleep)
        #expect(state.enabled == [.steps, .sleep])
        state.set(.steps, enabled: false)
        #expect(state.enabled == [.sleep] && state.lastRead(.steps) == nil)
        #expect(state.anchor(.sleep) == Data([1]))
    }

    @Test("Leaving Health leaves nothing behind")
    func forgetAll() {
        let state = state()
        state.set(.weight, enabled: true)
        state.setAnchor(Data([2]), for: .weight)
        state.setLastUpload(Date())
        state.forgetAll()
        #expect(state.enabled.isEmpty && state.anchor(.weight) == nil && state.lastUpload == nil)
    }
}
