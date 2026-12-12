import Foundation
import HubAPI
import HubCore
import HubFixtures
import Testing

@testable import HubStore

@MainActor
@Suite("The server's updates in the app: look, offer, install, follow")
struct ServerUpdatesStoreTests {
    final class Clock: @unchecked Sendable {
        var date = Date(timeIntervalSince1970: 1_800_000_000)
    }

    func store(
        failures: [MockFailure] = [], offered: Bool = true, clock: Clock = Clock(), suite: String = UUID().uuidString
    ) -> (ServerUpdatesStore, UserDefaults) {
        var options = MockOptions.fixed
        options.latency = .zero
        options.failures = failures
        let defaults = UserDefaults(suiteName: suite)!
        defaults.removePersistentDomain(forName: suite)
        let store = ServerUpdatesStore(
            client: MockHubClient(options: options), isOffered: { offered }, defaults: defaults,
            now: { clock.date }, pollInterval: .milliseconds(5), installDeadline: .seconds(5))
        return (store, defaults)
    }

    @Test("A hub that does not say it has updates is never asked")
    func gated() async {
        let (store, _) = store(offered: false)
        await store.load()
        await store.check()
        await store.foregroundCheck()
        #expect(store.updates == nil && !store.isAvailable)
    }

    @Test("A 404 not_found hides the section; a hub that has the routes shows it")
    func notOnThisServer() async {
        let (absent, _) = store(failures: [MockFailure("GET /updates", .notFound)])
        await absent.load()
        #expect(absent.presence == .absent && !absent.isAvailable)
        let (present, _) = store()
        await present.load()
        #expect(present.presence == .present && present.isAvailable)
        #expect(present.updates?.latest?.version == "1.5.7")
    }

    /// A store over the mock whose last install ended as `status`, already read.
    func loaded(status: UpdateStatus, clock: Clock) async -> ServerUpdatesStore {
        var options = MockOptions.fixed
        options.latency = .zero
        let client = MockHubClient(options: options)
        await client.server.setUpdateStatus(status)
        let store = ServerUpdatesStore(
            client: client, isOffered: { true }, defaults: UserDefaults(suiteName: UUID().uuidString)!,
            now: { clock.date })
        await store.load()
        return store
    }

    @Test("Check for updates asks the server to look, and an older server's 404 reads GET /updates instead")
    func check() async {
        let (current, defaults) = store()
        await current.check()
        #expect(current.updates?.checkedAt != nil && current.problem == nil)
        #expect(defaults.double(forKey: ServerUpdatesStore.checkedKey) > 0)
        #expect(!current.checksOnlyDaily)

        let (older, _) = store(failures: [MockFailure("POST /updates/check", .notFound)])
        await older.check()
        #expect(older.presence == .present && older.updates?.current == "1.5.6" && older.problem == nil)
    }

    @Test("After an older server's 404 nothing counts as searched and the screen says it looks once a day")
    func olderServerChecksDaily() async {
        let suite = UUID().uuidString
        let (older, defaults) = store(failures: [MockFailure("POST /updates/check", .notFound)], suite: suite)
        await older.load()
        #expect(!older.checksOnlyDaily)
        await older.check()
        #expect(older.checksOnlyDaily && older.lastChecked == nil && older.problem == nil)

        let again = ServerUpdatesStore(client: MockHubClient(options: .fixed), isOffered: { true }, defaults: defaults)
        await again.load()
        #expect(again.checksOnlyDaily, "kept for that server version on this device")
        await again.check()
        #expect(!again.checksOnlyDaily, "a server that has the route gets the search back")

        defaults.set("1.5.5", forKey: ServerUpdatesStore.dailyOnlyKey)
        let updated = ServerUpdatesStore(client: MockHubClient(options: .fixed), isOffered: { true }, defaults: defaults)
        await updated.load()
        #expect(!updated.checksOnlyDaily, "seen on another version: the search comes back")
        updated.forget()
        #expect(defaults.string(forKey: ServerUpdatesStore.dailyOnlyKey) == nil)

        let (foreground, _) = store(failures: [MockFailure("POST /updates/check", .notFound)])
        await foreground.foregroundCheck()
        #expect(foreground.checksOnlyDaily)
    }

    @Test("A finished install is shown while it is news: less than a day old, never without a date")
    func resultWhileNews() async {
        let clock = Clock()
        let done = UpdateStatus(
            state: .done, version: "1.5.6", from: "1.5.5", at: Instant.format(clock.date.addingTimeInterval(-2 * 3_600)))
        let store = await loaded(status: done, clock: clock)
        #expect(store.lastResult?.state == .done)
        clock.date.addTimeInterval(21 * 3_600)
        #expect(store.lastResult?.state == .done)
        clock.date.addTimeInterval(2 * 3_600)
        #expect(store.lastResult == nil, "the banner does not stay for good")

        let undated = await loaded(status: UpdateStatus(state: .done, version: "1.5.6", at: ""), clock: Clock())
        #expect(undated.lastResult == nil)
        let ahead = await loaded(
            status: UpdateStatus(state: .done, version: "1.5.6", at: Instant.format(Clock().date.addingTimeInterval(600))),
            clock: Clock())
        #expect(ahead.lastResult?.state == .done, "a server clock ahead of the device still counts as news")
    }

    @Test("A failed install stays shown while its release is still the one offered")
    func failureWhileOffered() async {
        let clock = Clock()
        let old = Instant.format(clock.date.addingTimeInterval(-3 * 86_400))
        let rolledBack = await loaded(
            status: UpdateStatus(state: .rolledBack, version: "1.5.7", from: "1.5.6", reason: "unhealthy", at: old),
            clock: clock)
        #expect(rolledBack.lastResult?.state == .rolledBack)
        let earlier = await loaded(
            status: UpdateStatus(state: .failed, version: "1.5.5", from: "1.5.4", reason: "download", at: old), clock: clock)
        #expect(earlier.lastResult == nil)
    }

    @Test("The mode is chosen on the server, and put back when it refuses")
    func mode() async {
        let (current, _) = store()
        await current.load()
        await current.setMode(.auto)
        #expect(current.updates?.mode == .auto)
        let (refused, _) = store(failures: [MockFailure("PUT /updates", .upstream(detail: "down"))])
        await refused.load()
        await refused.setMode(.never)
        #expect(refused.updates?.mode == .ask && refused.problem != nil)
    }

    @Test("Install goes through fetching, restarting and checking to done, and tells it once")
    func install() async throws {
        let clock = Clock()
        let (store, _) = store(clock: clock)
        var finished: [UpdateStatus] = []
        store.onFinish = { finished.append($0) }
        await store.load()
        await store.install()
        #expect(store.installState == .fetching)
        var seen: [UpdateStatus.State] = []
        for _ in 0..<400 where store.lastResult == nil {
            if let state = store.installState, seen.last != state { seen.append(state) }
            try await Task.sleep(for: .milliseconds(5))
        }
        #expect(seen.first == .fetching && seen.last != nil)
        #expect(store.lastResult?.state == .done && store.installState == nil)
        #expect(store.updates?.current == "1.5.7" && store.updates?.latest == nil)
        #expect(finished.map(\.state) == [.done])
        clock.date.addTimeInterval(3 * 86_400)
        #expect(store.lastResult?.state == .done, "an install this app followed stays told on this screen")
    }

    @Test("A 409 is said by its code and the state read again")
    func refusals() async {
        let (notLatest, _) = store(failures: [MockFailure("POST /updates/install", .server(status: 409, code: "not_latest", detail: nil))])
        await notLatest.load()
        await notLatest.install()
        #expect(notLatest.problem == .notLatest, "\(String(describing: notLatest.problem))")
        #expect(notLatest.updates != nil)
        let (byHand, _) = store(failures: [MockFailure("POST /updates/install", .server(status: 409, code: "not_set_up", detail: nil))])
        await byHand.load()
        await byHand.install()
        #expect(byHand.problem == .notSetUp)
        let (busy, _) = store(failures: [MockFailure("POST /updates/install", .server(status: 409, code: "busy", detail: nil))])
        await busy.load()
        await busy.install()
        #expect(busy.problem == .busy)
    }

    @Test("Back in the foreground it looks at most every six hours, then offers the release")
    func foreground() async {
        let clock = Clock()
        let (store, _) = store(clock: clock)
        await store.foregroundCheck()
        #expect(store.proposal?.version == "1.5.7")
        let first = store.lastChecked
        #expect(first != nil)
        store.decline("1.5.7")
        clock.date.addTimeInterval(3_600)
        await store.foregroundCheck()
        #expect(store.lastChecked == first && store.proposal == nil)
        clock.date.addTimeInterval(7 * 3_600)
        await store.foregroundCheck()
        #expect(store.lastChecked != first && store.proposal == nil)
    }

    @Test("Not now is kept for that version on this device only, and Install closes the offer")
    func notNow() async {
        let suite = UUID().uuidString
        let (first, defaults) = store(suite: suite)
        await first.foregroundCheck()
        #expect(first.proposal != nil)
        first.decline("1.5.7")
        #expect(first.proposal == nil && first.declined == ["1.5.7"])
        let again = ServerUpdatesStore(client: MockHubClient(options: .fixed), isOffered: { true }, defaults: defaults)
        #expect(again.declined == ["1.5.7"])

        let (second, _) = store()
        await second.foregroundCheck()
        await second.install()
        #expect(second.proposal == nil && second.installState != nil)
        second.stopFollowing()
    }

    @Test("The offer shows only in Ask: not in Automatic, not in Never")
    func offerOnlyInAsk() async {
        for (mode, offered) in [(UpdateMode.ask, true), (.auto, false), (.never, false)] {
            let (store, _) = store()
            await store.load()
            await store.setMode(mode)
            await store.foregroundCheck()
            #expect((store.proposal != nil) == offered, "mode \(mode)")
        }
    }

    @Test("With Never chosen the app does not ask the server to look")
    func never() async {
        let (store, _) = store()
        await store.load()
        await store.setMode(.never)
        let before = store.updates?.checkedAt
        await store.foregroundCheck()
        #expect(store.updates?.checkedAt == before)
    }
}
