import HubAPI
import HubCore
import HubDesign
import HubDesignGallery
import HubStore
import SwiftUI
import XCTest

@testable import Lineup

/// Sessions on the Mac (DESIGN §6.7): the list beside a transcript, search, a sub-agent, the
/// empty index, a transcript read by small pages; `sessions-*-mac-<light|dark>.png`.
@MainActor
final class SessionsSnapshots: XCTestCase {
    private let importer = "3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f"

    func testSessionsScreens() async throws {
        let model = AppModel.preview()
        let store = model.sessions
        await store.refresh()
        await store.refreshFacets()
        await store.loadDetail(importer)
        await prime(.session(importer), in: store)
        await prime(.session(importer, message: 2), in: store)
        await prime(TranscriptTarget(sessionID: importer, stream: "agent-a7c1", agentTitle: "Check the other importers"), in: store)
        _ = try await store.search(SessionSearchQuery("importer"), includeAutomations: false)
        _ = try await store.sessions(matching: SessionSearchQuery("repo:widgets"), includeAutomations: false)

        try snapshot(SessionsScreen(), model: model, named: "sessions")

        model.router.showDetail(TranscriptTarget.session(importer).route)
        try snapshot(SessionsScreen(), model: model, named: "sessions-transcript")
        try snapshot(
            SessionsScreen(agent: TranscriptTarget(sessionID: importer, stream: "agent-a7c1", agentTitle: "Check the other importers")),
            model: model, named: "sessions-agent")


        model.router.showDetail(TranscriptTarget.session(importer, message: 2).route)
        try snapshot(SessionsScreen(initialQuery: "importer"), model: model, named: "sessions-search")
        try snapshot(SessionsScreen(initialQuery: "repo:widgets"), model: model, named: "sessions-search-tokens")
        model.router.showDetail(nil)

        await store.apply(SessionFilter(machine: "nowhere"))
        try snapshot(SessionsScreen(), model: model, named: "sessions-filtered-empty")
        await store.apply(SessionFilter())

        var empty = MockOptions.fixed
        empty.scenario = .empty
        let emptyModel = AppModel.preview(empty)
        await emptyModel.sessions.refresh()
        try snapshot(SessionsScreen(), model: emptyModel, named: "sessions-empty")

        let skeletonModel = AppModel.preview()
        try snapshot(SessionsScreen(), model: skeletonModel, named: "sessions-skeleton")

        let offlineModel = AppModel.preview()
        await offlineModel.sessions.refresh()
        await offlineModel.sessions.refreshFacets()
        let mock = try XCTUnwrap(offlineModel.repository.client as? MockHubClient)
        await mock.setOffline(true)
        await offlineModel.sessions.refresh()
        XCTAssertEqual(offlineModel.sessions.state.error?.isConnectivity, true)
        try snapshot(SessionsScreen(), model: offlineModel, named: "sessions-offline")
    }

    /// Driving a session from the app (§8.4) on the demo hub, whose "mac" is ready: a message
    /// sent, running and asking a permission under the transcript; the rights page; a new
    /// session; the computers' switches in Réglages.
    func testDrivingASessionFromTheApp() async throws {
        let model = AppModel.preview()
        let store = model.sessions
        let remote = model.sessionsRemote
        await store.refresh()
        await store.loadDetail(importer)
        await prime(.session(importer), in: store)
        await remote.refreshOverview()
        XCTAssertEqual(remote.overview?.machine("mac")?.ready, true)
        XCTAssertTrue(remote.canDrive(store.summary(importer)))

        _ = try await remote.send(RemoteSend(sessionID: importer, text: "Run the tests again"), key: "snapshot-send")
        // The demo's runner takes a step every 1.5 s of wall time: queued, running, then a prompt.
        for _ in 0..<3 {
            try await Task.sleep(for: .seconds(1.6))
            await remote.refresh(session: importer)
        }
        XCTAssertEqual(remote.pending(for: importer).first?.kind, .permission)
        await remote.refreshPending()
        XCTAssertEqual(model.summary(of: .sessions).count, 1, "the prompt waiting is the count of Sessions")

        model.router.showDetail(TranscriptTarget.session(importer).route)
        try snapshot(SessionsScreen(), model: model, named: "sessions-remote-prompt", settle: 2)

        await remote.refreshRights(importer)
        XCTAssertNotNil(remote.rights(for: importer).value?.rights)
        try snapshot(SessionRightsScreen(sessionID: importer), model: model, named: "sessions-remote-rights")
        try snapshotScreen(.sessions(.newSession), named: "sessions-remote-new", model: model)
        try snapshot(SessionsSettings(), model: model, named: "sessions-remote-settings")
    }

    /// The Sommaire in the inspector column (⌥⌘0) and the find bar on a match (⌘F).
    func testTranscriptOutlineAndFind() async throws {
        let model = AppModel.preview()
        let store = model.sessions
        await store.refresh()
        await store.loadDetail(importer)
        await prime(.session(importer), in: store)
        model.router.showDetail(TranscriptTarget.session(importer).route)
        defer { SessionsLaunch.preset = [:] }

        SessionsLaunch.preset = ["SessionsOutline": "1"]
        try snapshot(SessionsScreen(), model: model, named: "sessions-outline", settle: 2)

        SessionsLaunch.preset = ["SessionsFind": "Bash"]
        try snapshot(SessionsScreen(), model: model, named: "sessions-find", settle: 2.5)
    }

    /// The Dépôt, Ordinateur and Période popovers' content, side by side, one choice set in each.
    func testFilterPopovers() async throws {
        let model = AppModel.preview()
        await model.sessions.refreshFacets()
        let facets = try XCTUnwrap(model.sessions.facets.value)
        let choices = HStack(alignment: .top, spacing: Spacing.xxl) {
            SessionsChoices {
                SessionsRepoPicker(repos: facets.repos, selection: .constant(facets.repos.first?.repo))
            }
            SessionsChoices {
                SessionsMachinePicker(machines: facets.machines, selection: .constant(nil))
            }
            SessionsChoices {
                SessionsPeriodPicker(selection: .constant(.week))
            }
        }
        .padding(Spacing.xxl)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        for scheme in [ColorScheme.light, .dark] {
            let data = try XCTUnwrap(
                MacSnapshot.png(of: choices.lineupEnvironment(model), size: CGSize(width: 960, height: 520), colorScheme: scheme))
            let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.png")
            attachment.name = "sessions-filter-popovers-mac-\(scheme == .dark ? "dark" : "light").png"
            attachment.lifetime = .keepAlways
            add(attachment)
        }
    }

    /// A search hit inside a sub-agent: its session's row selected, the sub-agent shown at the hit.
    func testSubAgentHitOpensAtTheMessage() async throws {
        let model = AppModel.preview()
        let store = model.sessions
        await store.refresh()
        await store.loadDetail(importer)
        let search = try await store.search(SessionSearchQuery("reading"), includeAutomations: true)
        let result = try XCTUnwrap(search.results.first { $0.session.id == importer })
        let hit = try XCTUnwrap(result.hits.first { $0.stream != "main" }, "the mock finds words in sub-agent streams")
        let agent = TranscriptTarget(sessionID: importer, stream: hit.stream, message: hit.index)
        await prime(agent, in: store)

        let selection = SessionsMacSelection(agent)
        XCTAssertEqual(selection.detail, .session(importer))
        XCTAssertEqual(selection.agent, agent)
        model.router.showDetail(selection.detail?.route)
        try snapshot(SessionsScreen(agent: selection.agent), model: model, named: "sessions-agent-hit", settle: 1.6)
    }

    /// A transcript opened mid-way on pages of four: the skeleton rows at both ends.
    func testTranscriptOpenedMidway() async throws {
        let model = AppModel.preview()
        let paged = SessionsStore(repository: model.repository, messagePageSize: 4)
        await paged.refresh()
        await paged.loadDetail(importer)
        let target = TranscriptTarget.session(importer, message: 9)
        await prime(target, in: paged)
        model.router.showDetail(target.route)
        try snapshot(SessionsScreen().environment(paged), model: model, named: "transcript-paged")
    }

    private func prime(_ target: TranscriptTarget, in store: SessionsStore) async {
        let transcript = TranscriptModel(target: target)
        await transcript.load(using: store)
    }

    private func snapshot(_ view: some View, model: AppModel, named name: String, settle: TimeInterval = 1.2) throws {
        let root = NavigationStack { view }.lineupEnvironment(model)
        for scheme in [ColorScheme.light, .dark] {
            let data = try XCTUnwrap(MacSnapshot.png(of: root, colorScheme: scheme, settle: settle), name)
            let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.png")
            attachment.name = "\(name)-mac-\(scheme == .dark ? "dark" : "light").png"
            attachment.lifetime = .keepAlways
            add(attachment)
        }
    }
}

/// The logic behind the Sessions screens, on the mock's fixtures.
@MainActor
final class SessionsLogicTests: XCTestCase {
    private let importer = "3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f"

    func testResumeCommandOnlyForUUIDs() {
        XCTAssertEqual(ResumeCommand.command(for: importer), "claude --resume \(importer)")
        XCTAssertEqual(
            ResumeCommand.command(for: "3F2A9C1E-7B4D-4C2A-9E51-0A8B6C1D2E3F"), "claude --resume \(importer)")
        XCTAssertNil(ResumeCommand.command(for: "abc"))
        XCTAssertNil(ResumeCommand.command(for: "\(importer); rm -rf ~"))
        XCTAssertNil(ResumeCommand.command(for: ""))
        XCTAssertNil(ResumeCommand.command(for: "3f2a9c1e7b4d4c2a9e510a8b6c1d2e3f"))
    }

    func testSearchQueryTokens() {
        let query = SessionSearchQuery("importer repo:widgets branche:fix/x sur:Mac avant:2026-11-01 après:2026-10-01 dates")
        XCTAssertEqual(query.text, "importer dates")
        XCTAssertEqual(query.repo, "widgets")
        XCTAssertEqual(query.branch, "fix/x")
        XCTAssertEqual(query.machine, "mac")
        XCTAssertEqual(query.before, LocalDay(year: 2026, month: 11, day: 1))
        XCTAssertEqual(query.after, LocalDay(year: 2026, month: 10, day: 1))
        let filter = query.endpointFilter(kind: .interactive)
        XCTAssertEqual(filter.to, "2026-10-31")
        XCTAssertEqual(filter.from, "2026-10-02", "après: is exclusive, like avant:")

        let unknown = SessionSearchQuery("http://x.y foo: bar:baz")
        XCTAssertEqual(unknown.text, "http://x.y foo: bar:baz")
        XCTAssertFalse(unknown.hasTokens)
        XCTAssertFalse(SessionSearchQuery("repo:widgets").hasWords)

        let badDates = SessionSearchQuery("importer avant:hier après:2026-13-45")
        XCTAssertEqual(badDates.text, "importer avant:hier après:2026-13-45")
        XCTAssertNil(badDates.before)
        XCTAssertNil(badDates.after)
    }

    func testPeriodFilter() {
        let today = LocalDay(year: 2026, month: 11, day: 26)
        XCTAssertEqual(SessionFilter(period: .week).endpointFilter(today: today).from, "2026-11-20")
        XCTAssertNil(SessionFilter().endpointFilter(today: today).from)
        XCTAssertTrue(SessionFilter().isDefault)
        XCTAssertTrue(SessionFilter(machine: "mac").narrowsBeyondKind)
    }

    func testDaysGroupNewestFirst() {
        let paris = TimeZone(identifier: "Europe/Paris")!
        func at(_ text: String) -> Date { ISO8601DateFormatter().date(from: text)! }
        let sessions = [
            SessionSummary(id: "a", machine: "mac", lastAt: at("2026-11-26T13:00:00Z")),
            SessionSummary(id: "b", machine: "mac", lastAt: at("2026-11-25T23:30:00Z")),
            SessionSummary(id: "c", machine: "mac", lastAt: at("2026-11-25T10:00:00Z")),
        ]
        let groups = SessionDays.group(sessions, in: paris)
        XCTAssertEqual(groups.map(\.day.description), ["2026-11-26", "2026-11-25"])
        XCTAssertEqual(groups[0].sessions.map(\.id), ["a", "b"])
    }

    func testIndexedSinceUsesOrdinal() {
        let today = LocalDay(year: 2026, month: 11, day: 26)
        XCTAssertTrue(SessionsCopy.indexedSince(LocalDay(year: 2026, month: 10, day: 1), today: today).contains("1er"))
        XCTAssertFalse(SessionsCopy.indexedSince(LocalDay(year: 2026, month: 10, day: 12), today: today).contains("er "))
    }

    func testRedactionNeverShowsTheMark() {
        let text = SessionsCopy.redacted("token [secret] here")
        XCTAssertFalse(String(text.characters).contains("[secret]"))
        XCTAssertFalse(SessionsCopy.redactedMarkdown("a [secret] b").contains("[secret]"))
    }

    func testSnippetsDropInlineMarkdown() {
        XCTAssertEqual(SessionsCopy.plainSnippet("lit l'heure en `Europe/Paris` et «importe»"), "lit l'heure en Europe/Paris et «importe»")
        XCTAssertEqual(SessionsCopy.plainSnippet("## Plan\n**Corrige** le *parseur* de #412"), "Plan\nCorrige le parseur de #412")
        XCTAssertEqual(SessionsCopy.plainSnippet("2 * 3 * 4"), "2 * 3 * 4")
    }

    func testSessionsUpstreamIsTheServer() {
        let at = Date(timeIntervalSince1970: 1_800_000_000)
        XCTAssertEqual(SessionsCopy.errorCase(.upstream(detail: "502"), lastSync: at), .server(lastSync: at))
    }

    func testTargetsRoundTripThroughRoutes() {
        let transcript = TranscriptTarget.session(importer, message: 6)
        XCTAssertEqual(TranscriptTarget(route: transcript.route), transcript)
        let agent = TranscriptTarget(sessionID: importer, stream: "agent-a7c1")
        XCTAssertEqual(TranscriptTarget(route: agent.route), agent)
        XCTAssertNil(TranscriptTarget(route: .today(.inbox)))
        XCTAssertNil(TranscriptTarget(route: nil))
    }

    func testStoreFreshThenFiltered() async throws {
        let model = AppModel.preview()
        let store = model.sessions
        await store.refresh()
        XCTAssertTrue(store.state.isFresh)
        XCTAssertEqual(store.state.value?.sessions.first?.machine, "windows")
        await store.apply(SessionFilter(machine: "windows"))
        XCTAssertEqual(Set(store.state.value?.sessions.map(\.machine) ?? []), ["windows"])
        await store.apply(SessionFilter(kind: .automation))
        XCTAssertTrue(store.state.value?.sessions.allSatisfy { $0.kind == .automation } ?? false)
    }

    func testStoreFailedAndOffline() async {
        var failing = MockOptions.fixed
        failing.scenario = .failing
        let failed = AppModel.preview(failing).sessions
        await failed.refresh()
        XCTAssertNotNil(failed.state.error)
        XCTAssertNil(failed.state.value)

        var offline = MockOptions.fixed
        offline.scenario = .offline
        let away = AppModel.preview(offline).sessions
        await away.refresh()
        XCTAssertEqual(away.state.error?.isConnectivity, true)
    }

    func testSecondStoreReadsTheSameCache() async {
        let model = AppModel.preview()
        await model.sessions.refresh()
        let second = SessionsStore(repository: model.repository)
        await second.refresh()
        XCTAssertNotNil(second.state.value)
    }

    func testListPagingFailureThenRetry() async throws {
        let model = AppModel.preview()
        let mock = try XCTUnwrap(model.repository.client as? MockHubClient)
        let store = SessionsStore(repository: model.repository, listPageSize: 2)
        await store.refresh()
        XCTAssertEqual(store.state.value?.sessions.count, 2)
        XCTAssertNotNil(store.state.value?.nextCursor)

        await mock.fail("GET /sessions", with: .server(status: 503, code: nil, detail: nil))
        await store.loadMore()
        XCTAssertTrue(store.loadMoreFailed)
        XCTAssertEqual(store.state.value?.sessions.count, 2)

        await mock.clearFailures()
        await store.loadMore()
        XCTAssertFalse(store.loadMoreFailed)
        XCTAssertEqual(store.state.value?.sessions.count, 4)

        await store.refresh()
        XCTAssertEqual(store.state.value?.sessions.count, 4, "a refresh keeps the pages already read")
        XCTAssertEqual(Set(store.state.value?.sessions.map(\.id) ?? []).count, 4)
    }

    func testSearchAndRecents() async throws {
        let defaults = UserDefaults(suiteName: "sessions-tests-\(UUID().uuidString)")!
        let model = AppModel.preview()
        let store = SessionsStore(repository: model.repository, defaults: defaults)
        let search = try await store.search(SessionSearchQuery("importer"), includeAutomations: false)
        XCTAssertGreaterThan(search.totalSessions, 0)
        XCTAssertTrue(search.results.allSatisfy { $0.hits.count <= 3 })
        let more = try await store.searchMore(SessionSearchQuery("importer"), includeAutomations: false, after: search)
        XCTAssertEqual(more, search, "no cursor, nothing more to read")
        store.remember(search: "importer")
        store.remember(search: "Importer")
        store.remember(search: "dates")
        XCTAssertEqual(store.recentSearches, ["dates", "Importer"])
    }

    func testTranscriptPagesMergeAndFind() async {
        let model = AppModel.preview()
        let transcript = TranscriptModel(target: .session(importer, message: 6))
        await transcript.load(using: model.sessions)
        XCTAssertEqual(transcript.phase, .loaded)
        XCTAssertEqual(transcript.highlighted, 6)
        XCTAssertEqual(transcript.messages.map(\.index), Array(0...14))
        XCTAssertEqual(transcript.promptIndices, [0, 6, 10, 12])
        XCTAssertEqual(transcript.coverage, .whole)

        transcript.apply(MessagesPage(messages: [Message(index: 14, role: .assistant, kind: .text, text: "x")], total: 15))
        XCTAssertEqual(transcript.messages.count, 15)

        transcript.findText = "IMPORTS"
        XCTAssertEqual(transcript.matches, [6, 8])
        transcript.findText = "reléves"
        XCTAssertEqual(transcript.matches, [0, 8])
        transcript.findText = "Bash"
        XCTAssertEqual(transcript.matches, [3, 13])
        XCTAssertEqual(transcript.nextMatch(), 13)
        XCTAssertEqual(transcript.nextMatch(), 3)
        XCTAssertEqual(transcript.previousMatch(), 13)
    }

    // MARK: Paging on pages of four (0-3, 4-7, 8-11, 12-14)

    private func pagedStore() -> (SessionsStore, AppModel) {
        let model = AppModel.preview()
        return (SessionsStore(repository: model.repository, messagePageSize: 4), model)
    }

    func testOpensOnThePageOfItsMessageThenLoadsBothWays() async {
        let (store, _) = pagedStore()
        let transcript = TranscriptModel(target: .session(importer, message: 9))
        await transcript.load(using: store)
        XCTAssertEqual(transcript.messages.map(\.index), [8, 9, 10, 11])
        XCTAssertEqual(transcript.highlighted, 9)
        XCTAssertTrue(transcript.hasEarlier)
        XCTAssertTrue(transcript.hasLater)
        XCTAssertEqual(transcript.coverage, .loadedPart)

        await transcript.loadEarlier(using: store)
        XCTAssertEqual(transcript.messages.map(\.index), Array(4...11))
        await transcript.loadLater(using: store)
        XCTAssertEqual(transcript.messages.map(\.index), Array(4...14))
        XCTAssertFalse(transcript.hasLater)
        await transcript.loadEarlier(using: store)
        XCTAssertEqual(transcript.messages.map(\.index), Array(0...14))
        XCTAssertFalse(transcript.hasEarlier)
        XCTAssertEqual(transcript.coverage, .whole)
    }

    func testRevealJoinsATouchingPageAndReplacesAFarOne() async {
        let (store, _) = pagedStore()
        let transcript = TranscriptModel(target: .session(importer))
        await transcript.load(using: store)
        XCTAssertEqual(transcript.messages.map(\.index), [0, 1, 2, 3])

        let near = await transcript.reveal(6, using: store)
        XCTAssertTrue(near)
        XCTAssertEqual(transcript.messages.map(\.index), Array(0...7))

        let far = await transcript.reveal(12, using: store)
        XCTAssertTrue(far)
        XCTAssertEqual(transcript.messages.map(\.index), [12, 13, 14])
        XCTAssertTrue(transcript.hasEarlier)
        await transcript.loadEarlier(using: store)
        XCTAssertEqual(transcript.messages.map(\.index), Array(8...14))
    }

    func testEdgeFailureThenRetry() async throws {
        let (store, model) = pagedStore()
        let mock = try XCTUnwrap(model.repository.client as? MockHubClient)
        let transcript = TranscriptModel(target: .session(importer, message: 5))
        await transcript.load(using: store)
        XCTAssertEqual(transcript.messages.map(\.index), [4, 5, 6, 7])

        await mock.fail("GET /sessions/*/messages", with: .server(status: 503, code: nil, detail: nil))
        await transcript.loadEarlier(using: store)
        await transcript.loadLater(using: store)
        XCTAssertTrue(transcript.failed(at: .top))
        XCTAssertTrue(transcript.failed(at: .bottom))
        XCTAssertEqual(transcript.messages.map(\.index), [4, 5, 6, 7])

        await mock.clearFailures()
        await transcript.loadEarlier(using: store)
        XCTAssertFalse(transcript.failed(at: .top))
        XCTAssertTrue(transcript.failed(at: .bottom))
        await transcript.loadLater(using: store)
        XCTAssertFalse(transcript.failed(at: .bottom))
        XCTAssertEqual(transcript.messages.map(\.index), Array(0...11))
    }

    func testReadingComesBackWhenTheDetailIsRebuilt() async {
        let (store, _) = pagedStore()
        let target = TranscriptTarget.session(importer, message: 9)
        let first = TranscriptModel(target: target)
        await first.load(using: store)
        await first.loadLater(using: store)
        store.keep(position: 13, for: target)

        let rebuilt = TranscriptModel(target: target)
        rebuilt.seed(from: store)
        XCTAssertEqual(rebuilt.phase, .loaded)
        XCTAssertEqual(rebuilt.messages.map(\.index), Array(8...14))
        XCTAssertEqual(rebuilt.restoredPosition, 13)
        XCTAssertNil(rebuilt.highlighted, "a restored reading is not highlighted again")

        await rebuilt.load(using: store)
        XCTAssertEqual(rebuilt.messages.map(\.index), Array(8...14), "revalidating keeps the window")
    }

    func testFindAndShareCoverTheWholeStream() async {
        let (store, _) = pagedStore()
        let transcript = TranscriptModel(target: .session(importer))
        await transcript.load(using: store)
        transcript.findText = "#412"
        XCTAssertEqual(transcript.matches, [])

        await transcript.loadWholeStream(using: store)
        XCTAssertEqual(transcript.coverage, .whole)
        XCTAssertEqual(transcript.messages.count, 15)
        XCTAssertEqual(transcript.matches, [14])

        let fresh = TranscriptModel(target: .session(importer, message: 9))
        await fresh.load(using: store)
        let text = await fresh.exportText(using: store, title: "Importer") { _ in "14:02" }
        XCTAssertTrue(text.hasPrefix("Importer"))
        XCTAssertTrue(text.contains("Les dates des relevés importés"))
        XCTAssertTrue(text.contains("La PR #412 est ouverte"))
    }

    func testWholeStreamFailureSaysOnlyTheLoadedPart() async throws {
        let (store, model) = pagedStore()
        let mock = try XCTUnwrap(model.repository.client as? MockHubClient)
        let transcript = TranscriptModel(target: .session(importer))
        await transcript.load(using: store)
        await mock.fail("GET /sessions/*/messages", with: .server(status: 503, code: nil, detail: nil))
        let text = await transcript.exportText(using: store, title: "Importer") { _ in "" }
        XCTAssertEqual(transcript.coverage, .failed)
        XCTAssertTrue(text.hasSuffix(SessionsCopy.string("sessions.transcript.share.partial")))
    }

    func testEveryPageReadsOfflineSubAgentsToo() async throws {
        let (store, model) = pagedStore()
        let mock = try XCTUnwrap(model.repository.client as? MockHubClient)
        let transcript = TranscriptModel(target: .session(importer))
        await transcript.load(using: store)
        await transcript.loadLater(using: store)
        await transcript.loadLater(using: store)
        let agent = TranscriptModel(target: TranscriptTarget(sessionID: importer, stream: "agent-a7c1"))
        await agent.load(using: store)
        XCTAssertFalse(agent.messages.isEmpty)

        await mock.setOffline(true)
        let offline = SessionsStore(repository: model.repository, messagePageSize: 4)
        let page2 = try await offline.messages(importer, page: 2)
        XCTAssertEqual(page2.messages.map(\.index), [8, 9, 10, 11])
        let agentPage = try await offline.messages(importer, stream: "agent-a7c1", page: 0)
        XCTAssertEqual(agentPage.messages.map(\.index), agent.messages.map(\.index))
        do {
            _ = try await offline.messages(importer, page: 3)
            XCTFail("page 3 was never read")
        } catch {
            XCTAssertTrue(error.isConnectivity)
        }
    }

    func testRetentionNoteGoesUnderTheFirstLineUnfolded() {
        let transcript = TranscriptModel(target: .session(importer))
        XCTAssertNil(transcript.retentionNoteIndex)
        transcript.noteUnfolded(13)
        transcript.noteUnfolded(3)
        XCTAssertEqual(transcript.retentionNoteIndex, 13)
    }

    func testAnchorIsTakenOncePerView() async {
        let (store, _) = pagedStore()
        let target = TranscriptTarget.session(importer, message: 9)
        let transcript = TranscriptModel(target: target)
        await transcript.load(using: store)
        XCTAssertEqual(transcript.takeAnchor(findOpen: false), 9)

        store.keep(position: 11, for: target)
        await transcript.load(using: store)
        XCTAssertNil(transcript.takeAnchor(findOpen: false), "back from a sub-agent: the hit is not shown again")
        XCTAssertEqual(store.reading(for: target)?.position, 11, "the reading position is kept")

        let rebuilt = TranscriptModel(target: target)
        rebuilt.seed(from: store)
        await rebuilt.load(using: store)
        XCTAssertNil(rebuilt.takeAnchor(findOpen: false), "a rebuilt view comes back at its reading")
    }

    func testFindAnchorIsTakenOnce() async {
        let transcript = TranscriptModel(target: .session(importer))
        await transcript.load(using: AppModel.preview().sessions)
        transcript.findText = "Bash"
        XCTAssertEqual(transcript.takeAnchor(findOpen: true), 3)
        XCTAssertNil(transcript.takeAnchor(findOpen: true))
    }

    func testShareWaitsForTheReadFindStarted() async throws {
        let (store, model) = pagedStore()
        let mock = try XCTUnwrap(model.repository.client as? MockHubClient)
        let transcript = TranscriptModel(target: .session(importer))
        await transcript.load(using: store)
        await mock.setLatency(.milliseconds(150))
        let finding = Task { await transcript.loadWholeStream(using: store) }
        while transcript.coverage != .loading { await Task.yield() }

        let text = await transcript.exportText(using: store, title: "Importer") { _ in "" }
        XCTAssertEqual(transcript.coverage, .whole)
        XCTAssertFalse(text.contains(SessionsCopy.string("sessions.transcript.share.partial")))
        XCTAssertTrue(text.contains("La PR #412 est ouverte"))
        await finding.value
    }

    func testReadingPinUndoesTheRelayoutDrift() {
        let start = Date(timeIntervalSince1970: 1_800_000_000)
        var pin = ReadingPin()

        XCTAssertNil(pin.reported(13, previous: 12, at: start), "a scroll is kept")
        XCTAssertNil(pin.reported(14, previous: 13, at: start.addingTimeInterval(5)))
        XCTAssertNil(pin.reported(15, previous: 14, at: start.addingTimeInterval(7)))
        XCTAssertEqual(
            pin.relayout(showing: 15, at: start.addingTimeInterval(7.05)), 14,
            "reported just before the size change: back to where the reading was")
        XCTAssertNil(pin.reported(14, previous: 15, at: start.addingTimeInterval(7.06)))
        XCTAssertEqual(pin.reported(15, previous: 14, at: start.addingTimeInterval(7.3)), 14, "and after it")
        XCTAssertNil(pin.reported(15, previous: 14, at: start.addingTimeInterval(9)), "the pin lets go")

        var appearing = ReadingPin()
        appearing.pin(13, at: start)
        XCTAssertEqual(appearing.reported(14, previous: 13, at: start.addingTimeInterval(0.2)), 13)
        XCTAssertNil(appearing.relayout(showing: nil, at: start.addingTimeInterval(3)))
    }

    func testReadingPinNeverUndoesAJump() {
        let start = Date(timeIntervalSince1970: 1_800_000_000)
        var pin = ReadingPin()
        pin.pin(13, at: start)
        pin.release()
        XCTAssertNil(pin.reported(6, previous: 13, at: start.addingTimeInterval(0.2)), "a Sommaire or chevron jump is kept")
        XCTAssertNil(pin.reported(7, previous: 6, at: start.addingTimeInterval(0.3)))

        XCTAssertEqual(pin.relayout(showing: 9, at: start.addingTimeInterval(5)), nil)
        pin.release()
        XCTAssertNil(pin.reported(2, previous: 9, at: start.addingTimeInterval(5.1)), "a finger scroll after a fold is kept")
    }

    func testCopiedAndSharedTextSayTheSecretIsMasked() {
        let transcript = TranscriptModel(target: .session(importer))
        transcript.apply(
            MessagesPage(
                messages: [
                    Message(index: 0, role: .user, kind: .prompt, text: "use token [secret] please"),
                    Message(index: 1, role: .assistant, kind: .text, text: "Done with [secret]."),
                ], total: 2))
        let text = transcript.plainText(title: "T") { _ in "" }
        let masked = SessionsCopy.string("sessions.transcript.secret")
        XCTAssertFalse(text.contains(SessionsCopy.secretMark))
        XCTAssertTrue(text.contains("use token \(masked) please"))
        XCTAssertEqual(SessionsCopy.redactedPlain("a [secret] b"), "a \(masked) b")
    }

    func testMacSelectionOfAMainStreamTarget() {
        let hit = TranscriptTarget.session(importer, message: 6)
        XCTAssertEqual(SessionsMacSelection(hit).detail, hit)
        XCTAssertNil(SessionsMacSelection(hit).agent)
        XCTAssertNil(SessionsMacSelection(nil).detail)
    }

    func testSelectionsArePerScreen() async {
        let store = AppModel.preview().sessions
        store.select(.session(importer), for: "list")
        store.select(.session(importer, message: 6), for: "search:importer")
        store.select(nil, for: "search:importer")
        XCTAssertEqual(store.selection(for: "list"), .session(importer))
        XCTAssertNil(store.selection(for: "search:importer"))
    }

    func testTokensOnlyQueryListsTheSessions() async throws {
        let store = AppModel.preview().sessions
        let query = SessionSearchQuery("repo:widgets")
        XCTAssertFalse(query.hasWords)
        let page = try await store.sessions(matching: query, includeAutomations: true)
        XCTAssertFalse(page.sessions.isEmpty)
        XCTAssertTrue(page.sessions.allSatisfy { $0.repo == "widgets" })
    }

    func testAgentSpanIsItsOwn() async {
        let model = AppModel.preview()
        await model.sessions.loadDetail(importer)
        let session = model.sessions.summary(importer)
        let agent = TranscriptModel(target: TranscriptTarget(sessionID: importer, stream: "agent-a7c1"))
        await agent.load(using: model.sessions)
        let span = agent.loadedSpan
        XCTAssertNotNil(span)
        if let span, let started = session?.startedAt, let last = session?.lastAt {
            XCTAssertGreaterThanOrEqual(span.start, started)
            XCTAssertLessThanOrEqual(span.end, last)
            XCTAssertLessThan(span.end.timeIntervalSince(span.start), last.timeIntervalSince(started))
        }
    }

    func testAgentStreamLoads() async {
        let model = AppModel.preview()
        let transcript = TranscriptModel(target: TranscriptTarget(sessionID: importer, stream: "agent-a7c1"))
        await transcript.load(using: model.sessions)
        XCTAssertEqual(transcript.phase, .loaded)
        XCTAssertFalse(transcript.messages.isEmpty)
    }
}
