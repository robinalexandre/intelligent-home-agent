import Foundation
import HubCore
import HubFixtures
import Testing

@testable import HubAPI

@Suite("The remote browser's exits and the rule of each site (hub-api.md §31)")
struct BrowserExitsTests {
    @Test("The routes")
    func routes() throws {
        #expect(Routes.Browser.exits().routeDescription == "GET /browser/exits")
        let save = Routes.Browser.saveExits(BrowserExitsUpdate(exits: [BrowserExit(kind: .direct)], rules: []))
        #expect(save.routeDescription == "PUT /browser/exits")
    }

    @Test("The fixture reads, every node with its type")
    func fixture() throws {
        let exits = try Fixtures.decode(BrowserExits.self, from: "browser-exits")
        #expect(exits.exits.map(\.kind) == [.direct, .vpn, .home])
        #expect(exits.exit(.vpn)?.country == "France" && exits.exit(.home)?.node == "100.64.0.7")
        #expect(exits.rules.map(\.domain) == ["shop.example", "bank.example"])
        #expect(exits.nodes?.map(\.type) == [.kernel, .userspace])
        #expect(exits.available == ["home", "vpn"])
    }

    @Test("An older or newer hub never costs the screen its answer")
    func lenient() throws {
        let newer = #"""
            {"exits": [{"kind": "direct"}, {"kind": "tor"}, {"id": "x"}],
             "rules": [{"domain": "a.example", "exit": "direct", "unavailable": true}, {"exit": "vpn"}],
             "nodes": [{"id": "100.64.0.9", "type": "hypervisor"}, {"name": "no id"}]}
            """#
        let read = try HubJSON.decode(BrowserExits.self, from: Data(newer.utf8))
        #expect(read.exits.map(\.kind) == [.direct, .unknown])
        #expect(read.rules.count == 1 && read.rules[0].unavailable)
        #expect(read.nodes?.count == 1 && read.nodes?[0].type == .unknown && read.nodes?[0].name == "100.64.0.9")
        let none = try HubJSON.decode(BrowserExits.self, from: Data(#"{"exits": [], "rules": [], "nodes": null}"#.utf8))
        #expect(none.nodes == nil && none.available.isEmpty)
    }

    @Test("A save sends no unavailable mark, and keeps what the hub marked")
    func encoding() throws {
        let marked = BrowserExit(kind: .vpn, country: "France", unavailable: true)
        let data = try HubJSON.encoder().encode(BrowserExitsUpdate(exits: [marked], rules: [SiteRule(domain: "a.example", exit: "vpn", unavailable: true)]))
        let text = String(decoding: data, as: UTF8.self)
        #expect(!text.contains("unavailable"))
        #expect(text.contains("\"country\":\"France\"") && text.contains("\"domain\":\"a.example\""))
    }

    @Test("The draft: exits turned on and off, rules added, moved and dropped")
    func draft() throws {
        var draft = BrowserExitsDraft(try Fixtures.decode(BrowserExits.self, from: "browser-exits"))
        let added = draft.addRule(domain: " News.Example. ", exit: "vpn")
        #expect(added && draft.rules.last == SiteRule(domain: "news.example", exit: "vpn"))
        let moved = draft.addRule(domain: "news.example", exit: "home")
        #expect(moved && draft.rules.filter { $0.domain == "news.example" }.count == 1)
        let blank = draft.addRule(domain: "  ", exit: "vpn")
        let unknown = draft.addRule(domain: "a.example", exit: "tor")
        #expect(!blank && !unknown)
        draft.setRule("shop.example", exit: "direct")
        #expect(draft.rules.first { $0.domain == "shop.example" }?.exit == "direct")
        draft.removeRule("shop.example")
        draft.set(.home, on: false)
        #expect(draft.exits.map(\.kind) == [.direct, .vpn] && draft.rules.isEmpty)
        draft.set(.home, on: true)
        draft.setNode("100.64.0.9")
        #expect(draft.exit(.home)?.node == "100.64.0.9")
        draft.set(.direct, on: false)
        #expect(draft.exit(.direct) != nil)
    }

    @Test("The demo saves exits, refuses a second exit of a kind and a node outside the tailnet")
    func mock() async throws {
        let client = fixedMock()
        let first = try await client.send(Routes.Browser.exits())
        var draft = BrowserExitsDraft(first)
        draft.setNode("100.64.0.9")
        draft.addRule(domain: "news.example", exit: "vpn")
        let saved = try await client.send(Routes.Browser.saveExits(draft.update))
        #expect(saved.exit(.home)?.node == "100.64.0.9" && saved.rules.contains { $0.domain == "news.example" })
        #expect(try await client.send(Routes.Browser.exits()) == saved)

        for bad in [
            BrowserExitsUpdate(exits: [BrowserExit(kind: .vpn), BrowserExit(kind: .vpn)], rules: []),
            BrowserExitsUpdate(exits: [BrowserExit(kind: .home, node: "100.64.0.99")], rules: []),
            BrowserExitsUpdate(exits: [BrowserExit(kind: .direct)], rules: [SiteRule(domain: "a.example", exit: "vpn")]),
        ] {
            do {
                _ = try await client.send(Routes.Browser.saveExits(bad))
                Issue.record("a wrong save is refused")
            } catch {
                if case .invalid = error {} else { Issue.record("\(error)") }
            }
        }
    }
}
