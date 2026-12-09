import Foundation
import HubCore
import HubFixtures
import Testing

@testable import HubAPI

@Suite("Adding a part to the server from the app (hub-api.md §2.9)")
struct ServerPartsTests {
    @Test("A level 6 row offers what the supervisor adds, with the confirmation to show first")
    func rows() throws {
        let list = try Fixtures.decode(FeatureList.self, from: "features")
        let byName = Dictionary(uniqueKeysWithValues: list.features.map { ($0.name, $0) })
        let cameras = try #require(byName["cameras"])
        let add = try #require(cameras.serverAdd)
        #expect(add.kind == .extra && add.name == "video" && add.downloadMB == 300 && cameras.canAddToServer)
        #expect(add.confirm.contains("300 Mo") && add.confirm.contains("redémarre"))
        #expect(byName["kb"]?.serverAdd?.kind == .brick)
        #expect(byName["meals"]?.serverAdd == nil && byName["meals"]?.canAddToServer == false)
    }

    @Test("An older hub has no server_add: no row offers it; a shape from a later hub costs nothing")
    func olderAndLater() throws {
        let old = try Fixtures.decode(FeatureList.self, from: "features-compat")
        #expect(old.features.allSatisfy { $0.serverAdd == nil && !$0.canAddToServer })
        let json = #"""
            {"features": [
              {"name": "a", "label": "A", "setting": "A", "on": false, "default": false, "served": false,
               "switchable": false, "restart_needed": false, "server_add": "soon"},
              {"name": "b", "label": "B", "setting": "B", "on": false, "default": false, "served": false,
               "switchable": false, "restart_needed": false,
               "server_add": {"kind": "container", "name": "b", "download_mb": "many"}}
            ]}
            """#
        let later = try HubJSON.decode(FeatureList.self, from: Data(json.utf8))
        #expect(later.features[0].serverAdd == nil)
        let part = try #require(later.features[1].serverAdd)
        #expect(part.kind == .unknown && part.downloadMB == 0 && !later.features[1].canAddToServer)
    }

    @Test("The parts and the last job decode; an item of an unknown shape is left out")
    func parts() throws {
        let parts = try Fixtures.decode(ServerParts.self, from: "server-bricks")
        #expect(parts.mode == "supervisor" && parts.available && !parts.busy)
        #expect(parts.items.map(\.id) == ["brick.kb", "brick.whatsapp", "extra.video"])
        #expect(parts.items[1].on && parts.items[2].features == ["cameras"])
        let job = try #require(parts.job)
        #expect(job.state == .rolledBack && job.isFinal && !job.succeeded)
        #expect(job.stateLabel == "Remis comme avant" && job.reasonText?.hasPrefix("Le serveur") == true)
        #expect(job.steps.last == "rolled_back")
        let later = #"""
            {"mode": "supervisor", "available": true, "items": [
              {"kind": "brick", "name": "kb", "download_mb": 900, "confirm": "…", "on": false},
              {"kind": "from_a_later_hub", "unknown": true}
            ], "job": {"state": "teleporting", "state_label": "?"}}
            """#
        let newer = try HubJSON.decode(ServerParts.self, from: Data(later.utf8))
        #expect(newer.items.map(\.id) == ["brick.kb"] && newer.job?.state == .unknown && newer.job?.isFinal == false)
    }

    @Test("A job's progress follows its steps; a build counts as the download")
    func progress() {
        func job(_ state: ServerJob.State) -> ServerJob { ServerJob(id: "j", state: state, stateLabel: "") }
        #expect(job(.preparing).progress == 0 && job(.pulling).progress == 0.25)
        #expect(job(.building).progress == job(.pulling).progress)
        #expect(job(.checking).progress == 0.75 && job(.done).progress == 1 && job(.done).succeeded)
        #expect(!job(.starting).isFinal && job(.broken).isFinal)
        let part = ServerAdd(kind: .brick, name: "kb", label: "kb", downloadMB: 900, confirm: "")
        #expect(ServerJob(id: "j", kind: "brick", name: "kb", state: .done, stateLabel: "").isFor(part))
        #expect(!ServerJob(id: "j", kind: "extra", name: "kb", state: .done, stateLabel: "").isFor(part))
    }

    @Test("Routes: the parts read, and a part asked for with the owner's confirmation only")
    func routes() throws {
        let read = Routes.Features.serverParts()
        #expect(read.routeDescription == "GET /server/bricks" && query(read)["lang"] != nil)
        let part = ServerAdd(kind: .extra, name: "video", label: "la vidéo", downloadMB: 300, confirm: "…")
        let add = Routes.Features.addServerPart(part)
        #expect(add.routeDescription == "POST /server/bricks")
        let body = bodyObject(add.body)
        #expect(body["kind"] as? String == "extra" && body["name"] as? String == "video")
        #expect(body["on"] as? Bool == true && body["confirmed"] as? Bool == true)
        #expect(Set(body.keys) == ["kind", "name", "on", "confirmed"])
    }

    @Test("The demo's supervisor goes through the steps, then the row reads as set up")
    func mock() async throws {
        let client = fixedMock()
        let before = try await client.send(Routes.Features.list()).features.first { $0.name == "cameras" }
        let part = try #require(before?.serverAdd)
        let started = try #require(try await client.send(Routes.Features.addServerPart(part)).job)
        #expect(started.state == .preparing && !started.isFinal)
        var states: [ServerJob.State] = []
        for _ in 0..<6 {
            guard let job = try await client.send(Routes.Features.serverParts()).job else { break }
            states.append(job.state)
            if job.isFinal { break }
        }
        #expect(states == [.pulling, .starting, .checking, .done])
        let after = try await client.send(Routes.Features.list()).features.first { $0.name == "cameras" }
        #expect(after?.serverAdd == nil && after?.notInApp == nil)
    }
}
