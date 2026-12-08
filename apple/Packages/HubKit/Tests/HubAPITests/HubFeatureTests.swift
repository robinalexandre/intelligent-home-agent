import Foundation
import HubCore
import Testing

@testable import HubAPI

@Suite("What the hub says about itself and which features it serves")
struct HubFeatureTests {
    @Test("A feature's root list names it; an item or a core route names none")
    func rootPaths() {
        #expect(HubFeature(rootPath: "/dev") == .dev)
        #expect(HubFeature(rootPath: "/kb/graph") == .knowledge)
        #expect(HubFeature(rootPath: "/meals") == .meals)
        #expect(HubFeature(rootPath: "/location/zones") == .location)
        #expect(HubFeature(rootPath: "/portrait") == .portrait)
        #expect(HubFeature(rootPath: "/dreams") == .dreams)
        #expect(HubFeature(rootPath: "/dev/builds/b1") == nil)
        #expect(HubFeature(rootPath: "/overview") == nil)
    }

    @Test("The assistant's name is trimmed; missing or blank, it is Assistant")
    func assistantName() throws {
        let body = Data(#"{"assistant_name": "  Nova ", "languages": ["en", "fr"]}"#.utf8)
        let about = try HubJSON.decoder().decode(HubAbout.self, from: body)
        #expect(about.displayName == "Nova")
        #expect(about.languages == ["en", "fr"])
        #expect(about.features == nil)
        #expect(HubAbout().displayName == "Assistant")
        #expect(HubAbout(assistantName: "  ").displayName == "Assistant")
    }

    @Test("A 1.3.0 hub's /about reads as API level 0, with no release")
    func olderHub() throws {
        let body = Data(#"{"assistant_name": "Sam", "languages": ["fr", "en"], "features": ["chat", "devices", "main_channels", "overview", "portrait", "requests", "settings"]}"#.utf8)
        let about = try HubJSON.decoder().decode(HubAbout.self, from: body)
        #expect(about.level == 0)
        #expect(about.version == nil)
        #expect(about.features?.contains("chat") == true)
    }

    @Test("A newer hub's level and release are read; a field of an unknown shape is left out")
    func newerHub() throws {
        let body = Data(#"{"assistant_name": "Sam", "api_level": 7, "version": "9.1.0", "later": {"x": 1}}"#.utf8)
        let about = try HubJSON.decoder().decode(HubAbout.self, from: body)
        #expect(about.level == 7)
        #expect(about.version == "9.1.0")
        let odd = Data(#"{"assistant_name": "Sam", "api_level": "2", "languages": "fr"}"#.utf8)
        let read = try HubJSON.decoder().decode(HubAbout.self, from: odd)
        #expect(read.level == 0)
        #expect(read.languages == nil)
        #expect(read.displayName == "Sam")
    }

    @Test("/about needs no token; a hub's 404 not_found marks a feature as not served")
    func watching() async throws {
        let mock = MockHubClient(options: MockOptions(failures: [MockFailure("GET /dev", .notFound)]))
        let seen = FeatureEvents()
        let client = FeatureWatchingClient(mock) { feature, served in await seen.add(feature, served) }
        #expect(try await client.send(Routes.Hub.about()).displayName == "Assistant")
        _ = try? await client.send(Routes.Dev.activity())
        _ = try await client.send(Routes.Guides.list())
        #expect(await seen.events == [FeatureEvents.Event(feature: .dev, served: false), .init(feature: .guides, served: true)])
    }

    @Test("A bare 404 from a proxy hides nothing")
    func bareNotFound() async {
        let mock = MockHubClient(options: MockOptions(failures: [MockFailure("GET /dev", .server(status: 404, code: nil, detail: nil))]))
        let seen = FeatureEvents()
        let client = FeatureWatchingClient(mock) { feature, served in await seen.add(feature, served) }
        _ = try? await client.send(Routes.Dev.activity())
        #expect(await seen.events.isEmpty)
    }
}

actor FeatureEvents {
    struct Event: Equatable, Sendable {
        var feature: HubFeature
        var served: Bool
    }

    private(set) var events: [Event] = []

    func add(_ feature: HubFeature, _ served: Bool) {
        events.append(Event(feature: feature, served: served))
    }
}
