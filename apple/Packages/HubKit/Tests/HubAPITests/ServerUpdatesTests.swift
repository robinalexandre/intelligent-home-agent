import Foundation
import HubCore
import Testing

@testable import HubAPI

@Suite("The server's updates: the mode, the release, the install and its status (hub-api.md §24)")
struct ServerUpdatesTests {
    static let answer = """
        {"mode": "ask", "default_mode": "ask", "current": "1.5.6",
         "latest": {"version": "1.5.7", "published_at": "2026-12-15T10:00:00Z", "notes": ["Un", "Deux"]},
         "installable": true, "installing": false,
         "status": {"state": "rolled_back", "version": "1.5.5", "from": "1.5.4", "reason": "unhealthy", "at": "t"},
         "checked_at": "2026-12-15T11:00:00Z"}
        """

    @Test("The routes: read, look now, choose the mode, install, all in the app's language")
    func endpoints() {
        let read = Routes.Updates.get()
        #expect(read.method == .get && read.path == "/updates" && query(read) == ["lang": "fr"])
        let check = Routes.Updates.check()
        #expect(check.method == .post && check.path == "/updates/check" && check.body == nil)
        let set = Routes.Updates.setMode(.auto)
        #expect(set.method == .put && set.path == "/updates")
        #expect(bodyObject(set.body) as? [String: String] == ["mode": "auto"])
        let install = Routes.Updates.install("1.5.7")
        #expect(install.method == .post && install.path == "/updates/install")
        #expect(bodyObject(install.body) as? [String: String] == ["version": "1.5.7"])
    }

    @Test("The answer decodes, a state or a mode a later server adds included")
    func decoding() throws {
        let updates = try HubJSON.decoder().decode(ServerUpdates.self, from: Data(Self.answer.utf8))
        #expect(updates.current == "1.5.6" && updates.latest?.version == "1.5.7")
        #expect(updates.latest?.notes == ["Un", "Deux"] && updates.checkedAt != nil)
        #expect(updates.status?.state == .rolledBack && updates.status?.reason == "unhealthy")
        let later = Data(
            #"{"mode": "weekly", "current": "1.6.0", "latest": null, "installable": true, "status": {"state": "verifying"}, "extra": [1]}"#
                .utf8)
        let read = try HubJSON.decoder().decode(ServerUpdates.self, from: later)
        #expect(read.mode == .ask && read.status?.state == .unknown && read.latest == nil)
        #expect(!read.isInstalling)
    }

    @Test("Install shows for a later release on a server that installs, with nothing under way")
    func canInstall() {
        let release = ServerRelease(version: "1.5.7")
        var updates = ServerUpdates(current: "1.5.6", latest: release)
        #expect(updates.canInstall)
        updates.installable = false
        #expect(!updates.canInstall)
        updates.installable = true
        updates.installing = true
        #expect(!updates.canInstall)
        updates.installing = false
        updates.status = UpdateStatus(state: .restarting, version: "1.5.7")
        #expect(updates.isInstalling && !updates.canInstall)
        updates.status = UpdateStatus(state: .done, version: "1.5.7")
        #expect(!updates.isInstalling && updates.canInstall)
        #expect(!ServerUpdates(current: "1.5.7", latest: release).canInstall)
        #expect(!ServerUpdates(current: "1.5.6", latest: nil).canInstall)
    }

    @Test("Versions compare number by number, and a guess offers nothing")
    func versions() {
        #expect(ServerVersion.isNewer("1.10.0", than: "1.9.9"))
        #expect(!ServerVersion.isNewer("1.5.6", than: "1.5.6"))
        #expect(!ServerVersion.isNewer("1.4.9", than: "1.5.0"))
        #expect(!ServerVersion.isNewer("1.5", than: "1.4.0"))
        #expect(!ServerVersion.isNewer("1.5.7", than: ""))
    }

    @Test("A release said no to is not offered again, the next one is")
    func notNow() {
        let updates = ServerUpdates(current: "1.5.6", latest: ServerRelease(version: "1.5.7"))
        #expect(updates.offer(declined: [])?.version == "1.5.7")
        #expect(updates.offer(declined: ["1.5.7"]) == nil)
        let next = ServerUpdates(current: "1.5.6", latest: ServerRelease(version: "1.5.8"))
        #expect(next.offer(declined: ["1.5.7"])?.version == "1.5.8")
        var byHand = updates
        byHand.installable = false
        #expect(byHand.offer(declined: []) == nil)
    }

    @Test("The app looks again after six hours, and at once with no look yet")
    func schedule() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        #expect(UpdateCheckSchedule.isDue(lastChecked: nil, now: now))
        #expect(!UpdateCheckSchedule.isDue(lastChecked: now.addingTimeInterval(-3_600), now: now))
        #expect(UpdateCheckSchedule.isDue(lastChecked: now.addingTimeInterval(-7 * 3_600), now: now))
        #expect(UpdateCheckSchedule.isDue(lastChecked: now.addingTimeInterval(60), now: now))
    }

    @Test("A 409 says why the install was refused, a 404 not_found says the server has no updates")
    func refusals() {
        for code in ["not_latest", "not_set_up", "busy", "refused"] {
            let error = APIError.from(status: 409, body: Data(#"{"code": "\#(code)", "detail": "x"}"#.utf8), retryAfter: nil)
            #expect(error.updateRefusal?.rawValue == code)
        }
        #expect(APIError.server(status: 409, code: "name_taken_later", detail: nil).updateRefusal == nil)
        #expect(APIError.notFound.isNotOnThisServer)
        #expect(!APIError.server(status: 404, code: nil, detail: nil).isNotOnThisServer)
    }

    @Test("The mock server: look now, install one step at a time to done, refuse the rest")
    func mock() async throws {
        let mock = fixedMock()
        let start = try await mock.send(Routes.Updates.get())
        #expect(start.current == "1.5.6" && start.canInstall)
        #expect(try await mock.send(Routes.Updates.setMode(.never)).mode == .never)
        let looked = try await mock.send(Routes.Updates.check())
        #expect(looked.checkedAt != start.checkedAt)

        await #expect(throws: APIError.self) { try await mock.send(Routes.Updates.install("1.9.0")) }
        let started = try await mock.send(Routes.Updates.install("1.5.7"))
        #expect(started.isInstalling && started.status?.state == .fetching)
        do {
            _ = try await mock.send(Routes.Updates.install("1.5.7"))
            Issue.record("a second install must be refused")
        } catch {
            #expect(error.updateRefusal == .busy)
        }
        var states: [UpdateStatus.State] = []
        for _ in 0..<4 {
            states.append(try await mock.send(Routes.Updates.get()).status?.state ?? .unknown)
        }
        #expect(states == [.restarting, .checking, .done, .done])
        let done = try await mock.send(Routes.Updates.get())
        #expect(done.current == "1.5.7" && done.latest == nil && !done.isInstalling)
    }
}
