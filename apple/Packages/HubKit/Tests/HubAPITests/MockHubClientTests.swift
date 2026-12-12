import Foundation
import HubCore
import HubFixtures
import Testing
@testable import HubAPI

@Suite("MockHubClient")
struct MockHubClientTests {
    @Test("The confidential lists are read, and one list is replaced alone")
    func confidentialLists() async throws {
        let mock = fixedMock()
        let before = try await mock.send(Routes.settings())
        #expect(before.hasConfidential)
        let after = try await mock.send(
            Routes.updateSettings(SettingsUpdate(proGroups: before.proGroups, proRepos: ["acme/api"])))
        #expect(after.proRepos == ["acme/api"])
        #expect(after.proHosts == before.proHosts && after.proMachines == before.proMachines)
        let sent = try JSONEncoder().encode(SettingsUpdate(proGroups: ["work"], proHosts: ["intranet.acme.fr"]))
        let json = try #require(JSONSerialization.jsonObject(with: sent) as? [String: Any])
        #expect(json["pro_hosts"] as? [String] == ["intranet.acme.fr"] && json["pro_repos"] == nil)
    }

    @Test("Every read of the app answers and decodes")
    func everyRead() async throws {
        let mock = fixedMock()
        let overview = try await mock.send(Routes.overview())
        #expect(overview.generatedAt == Fixtures.now)
        #expect(try await mock.send(Routes.overview(space: .pro)).space == .pro)
        _ = try await mock.send(Routes.settings())
        _ = try await mock.send(Routes.Devices.list())
        _ = try await mock.send(Routes.Devices.me())
        _ = try await mock.send(Routes.Reminders.list(includePast: true))
        _ = try await mock.send(Routes.Reminders.get("2026-11-20-appeler-le-comptable"))
        _ = try await mock.send(Routes.Handoffs.list(includeDone: true))
        _ = try await mock.send(Routes.Handoffs.get("2026-11-26-fix-the-importer"))
        _ = try await mock.send(Routes.Tasks.list(includePast: true))
        let dev = try await mock.send(Routes.Dev.activity())
        #expect(dev.sources.ado?.refreshedBy == "windows")
        #expect(try await mock.send(Routes.Dev.build("b_29e80fbb")).steps.count == 2)
        #expect(try await mock.send(Routes.Dev.build("b_96f8c7ec")).stepsAvailable == false)
        let failed = try await mock.send(Routes.Dev.checkJob(pr: "widgets-412-117f2240", check: "build"))
        #expect(failed.job.state == .failed && failed.failedStep == 4 && failed.log?.step == 4)
        let passed = try await mock.send(Routes.Dev.checkJob(pr: "widgets-412-117f2240", check: "lint"))
        #expect(passed.job.state == .passed && passed.log == nil && passed.check.name == "lint")
        await #expect(throws: APIError.server(status: 409, code: "not_github", detail: "Not a GitHub Actions job of this PR.")) {
            try await mock.send(Routes.Dev.checkJob(pr: "widgets-421-385927a7", check: "build"))
        }
        await #expect(throws: APIError.notFound) {
            try await mock.send(Routes.Dev.checkJob(pr: "widgets-412-117f2240", check: "nope"))
        }
        _ = try await mock.send(Routes.Sessions.list())
        _ = try await mock.send(Routes.Sessions.facets())
        let session = try await mock.send(Routes.Sessions.get("3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f"))
        #expect(session.agents.count == 1)
        _ = try await mock.send(Routes.Sessions.get("8b1c2d3e-4f5a-4b6c-8d7e-9f0a1b2c3d4e"))
        _ = try await mock.send(Routes.Sessions.messages("8b1c2d3e-4f5a-4b6c-8d7e-9f0a1b2c3d4e"))
        let guides = try await mock.send(Routes.Guides.list())
        #expect(guides.guides.count == 3)
        for guide in guides.guides { _ = try await mock.send(Routes.Guides.get(guide.id)) }
        _ = try await mock.send(Routes.Guides.exerciseHistory(name: "Pompes"))
        _ = try await mock.send(Routes.Meals.day("2026-11-26"))
        _ = try await mock.send(Routes.notification("n_255f3a9d4c26a78096a8ce5b"))
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.notification("n_7c1e")) }
        _ = try await mock.send(Routes.Knowledge.graph())
        _ = try await mock.send(Routes.Knowledge.note("acme-deploy-window"))
        _ = try await mock.send(Routes.Knowledge.note("shop-search-cap"))
        _ = try await mock.send(Routes.Knowledge.search("deploy"))
        _ = try await mock.send(Routes.FollowUps.list())
        _ = try await mock.send(Routes.FollowUps.settings())
        _ = try await mock.send(Routes.Sentinel.overview())
        _ = try await mock.send(Routes.Sentinel.devices())
        _ = try await mock.send(Routes.Autonomy.overview())
        _ = try await mock.send(Routes.Autonomy.settings())
        _ = try await mock.send(Routes.Portrait.page())
        _ = try await mock.send(Routes.Dreams.page())
        let image = try await mock.send(Routes.Images.guide("images/847a90a36fa88b38bb3a8fcb607a1854252f02c1329d0a1cbc9913eadb226261.png"))
        #expect(image.count > 1000)
    }

    @Test("The overview orders attention by severity and counts each space")
    func overview() async throws {
        let mock = fixedMock()
        let overview = try await mock.send(Routes.overview())
        let severities = overview.attention.map(\.severity)
        #expect(severities == severities.sorted())
        #expect(overview.attention.first?.kind == .handoff)
        #expect([.needsYou, .failed].contains(overview.attention.first?.reason))
        #expect(overview.counts.attention == overview.counts.proAttention + overview.counts.persoAttention)
        #expect(overview.attention.contains { $0.itemID == "widgets-412-117f2240" && $0.reason == .ciFix })
        #expect(overview.attention.contains { $0.itemID == "shop-api-77-4dfef293" && $0.host == .ado })
        #expect(overview.ready.map(\.itemID) == ["widgets-420-ad4b837e", "widgets-433-f14854f9"])
        #expect(overview.running.contains { $0.itemID == "b_e7020cc9" })
        #expect(overview.today.meals?.meals == 3)
        #expect(overview.today.meals?.proteinG == 64)
        #expect(overview.today.lastWorkout != nil)
        #expect(overview.recentSessions.count == 3)

        let perso = try await mock.send(Routes.overview(space: .perso))
        #expect(perso.attention.allSatisfy { $0.space == .perso })
        #expect(perso.recentSessions.isEmpty)
        let pro = try await mock.send(Routes.overview(space: .pro))
        #expect(pro.today.meals == nil)
    }

    @Test("An unchanged resource answers 304; a write changes its ETag")
    func etags() async throws {
        let mock = fixedMock()
        guard case .modified(_, let etag?, _) = try await mock.fetch(Routes.Reminders.list(), ifNoneMatch: nil) else {
            Issue.record("expected a body with an ETag")
            return
        }
        #expect(try await mock.fetch(Routes.Reminders.list(), ifNoneMatch: etag) == .notModified)
        let update = Routes.Reminders.update(
            "2026-11-22-assurance-auto", ReminderForm(title: "Passeport", on: "2026-11-30"), rev: "d8e52c97aaedd0d9f92c79e97cbe516d86b74099")
        #expect(update.ifMatch == "d8e52c97aaedd0d9f92c79e97cbe516d86b74099")
        #expect(MockServer.unquote("W/\"a91f\"") == "a91f")
        #expect(MockServer.unquote(" \"a91f\" ") == "a91f")
        _ = try await mock.send(Routes.Reminders.done("2026-11-20-appeler-le-comptable"))
        #expect(try await mock.fetch(Routes.Reminders.list(), ifNoneMatch: etag).value != nil)
    }

    @Test("Reminders: create, done, restore, snooze, delete")
    func reminders() async throws {
        let mock = fixedMock()
        let created = try await mock.send(
            Routes.Reminders.create(ReminderForm(title: "Réserver le restaurant", on: "2026-11-28 19:00", group: "work")))
        #expect(created.reminder.id == "2026-11-26-reserver-le-restaurant")
        #expect(created.reminder.state == .later)
        #expect(created.reminder.space == .pro)

        let done = try await mock.send(Routes.Reminders.done("2026-11-20-appeler-le-comptable"))
        #expect(done.reminder.state == .past)
        #expect(done.reminder.closed == "2026-11-26 15:30")
        var list = try await mock.send(Routes.Reminders.list())
        #expect(!list.reminders.contains { $0.id == "2026-11-20-appeler-le-comptable" })

        let repeating = try await mock.send(Routes.Reminders.done("2026-11-03-arroser-les-plantes"))
        #expect(repeating.reminder.state == .later)
        #expect(repeating.reminder.done == "2026-11-26")

        let restored = try await mock.send(Routes.Reminders.restore("2026-11-20-appeler-le-comptable"))
        #expect(restored.reminder.state == .due)

        let snoozed = try await mock.send(Routes.Reminders.snooze("2026-11-20-appeler-le-comptable", until: "2026-11-27 09:00"))
        #expect(snoozed.reminder.state == .later)
        #expect(snoozed.reminder.on == "2026-11-27 09:00")

        _ = try await mock.send(Routes.Reminders.delete("2026-11-20-appeler-le-comptable"))
        list = try await mock.send(Routes.Reminders.list(includePast: true))
        #expect(!list.reminders.contains { $0.id == "2026-11-20-appeler-le-comptable" })
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Reminders.get("2026-11-20-appeler-le-comptable")) }
    }

    @Test("Places: the app adds, renames and deletes its own; the tasks waiting for them follow")
    func places() async throws {
        let mock = fixedMock()
        let zones = try await mock.send(Routes.Location.zones()).zones
        #expect(zones.map(\.source) == [.home, .spot, .spot, .app])
        let added = try await mock.send(
            Routes.Location.addZone(LocationPlaceForm(name: "La Plage", latitude: 47.1, longitude: -2.2, radiusM: 300)))
        #expect(added.zone.id == "la-plage" && added.zone.editable)
        await #expect(throws: APIError.nameTaken) {
            try await mock.send(
                Routes.Location.addZone(LocationPlaceForm(name: "le-lac", latitude: 47, longitude: -1, radiusM: 300)))
        }
        await #expect(throws: APIError.server(status: 409, code: "read_only", detail: "This place comes from the hub's configuration.")) {
            try await mock.send(Routes.Location.deleteZone("home"))
        }

        let task = try await mock.send(
            Routes.Location.addTask(
                ZoneTaskForm(zones: ["la-plage", "le-port"], kind: .enter, title: "Marée", request: "Donne-moi la marée.")))
        #expect(task.task.zoneName == "La Plage" && task.task.kind == .enter)
        #expect(task.task.placeIDs == ["la-plage", "le-port"] && task.task.placeNames == ["La Plage", "Le Port"])
        _ = try await mock.send(
            Routes.Location.updateZone("la-plage", LocationPlaceForm(name: "Plage Nord", latitude: 47.1, longitude: -2.2, radiusM: 400)))
        var tasks = try await mock.send(Routes.Location.tasks()).tasks
        let renamed = try #require(tasks.first { $0.id == task.task.id })
        #expect(renamed.placeNames == ["Plage Nord", "Le Port"] && renamed.rev != task.task.rev)

        let edited = try await mock.send(
            Routes.Location.updateTask(
                task.task.id, ZoneTaskForm(zones: ["home", "la-plage"], kind: .exit, title: "Marée", request: "Donne-moi la marée."),
                rev: renamed.rev))
        #expect(edited.task.zone == "home" && edited.task.kind == .exit)
        let run = try await mock.send(Routes.Location.runTask(task.task.id))
        #expect(run.task.id == task.task.id)
        _ = try await mock.send(Routes.Location.deleteZone("la-plage"))
        tasks = try await mock.send(Routes.Location.tasks()).tasks
        let kept = try #require(tasks.first { $0.id == task.task.id })
        #expect(kept.placeIDs == ["home"])
        _ = try await mock.send(Routes.Location.deleteTask(task.task.id, rev: kept.rev))
        tasks = try await mock.send(Routes.Location.tasks()).tasks
        #expect(!tasks.contains { $0.id == task.task.id })
        #expect(tasks.count == 3)
    }

    @Test("Mes positions: stays newest first, page by page, the days kept set and gone with the sharing")
    func positionHistory() async throws {
        let mock = fixedMock()
        let first = try await mock.send(Routes.Location.history(limit: 2))
        #expect(first.retentionDays == 3 && first.stays.count == 2)
        #expect(first.stays.map(\.start) == first.stays.map(\.start).sorted(by: >))
        #expect(first.stays[0].place == "Salle de sport")
        #expect(first.stays[1].place == "Musée du Louvre, 99 Rue de Rivoli, Saint-Germain-l'Auxerrois, Paris")
        let next = try #require(first.nextTo)
        let rest = try await mock.send(Routes.Location.history(to: next, limit: 50))
        #expect(rest.stays.count == 4 && rest.nextTo == nil)
        #expect(rest.stays[0].count == 212 && rest.stays[1].place == "Maison")
        #expect(rest.stays.last?.place == nil)
        #expect(Set((first.stays + rest.stays).map(\.id)).count == 6)

        #expect(try await mock.send(Routes.Location.historySettings()).historyDays == 3)
        #expect(try await mock.send(Routes.Location.setHistorySettings(days: 30)).historyDays == 30)
        await #expect(throws: APIError.self) { try await mock.send(Routes.Location.setHistorySettings(days: 400)) }
        _ = try await mock.send(Routes.Location.setHistorySettings(days: 0))
        #expect(try await mock.send(Routes.Location.history()).stays.isEmpty)
        _ = try await mock.send(Routes.Location.forget())
        #expect(try await mock.send(Routes.Location.history()).stays.isEmpty)
    }

    @Test("Switches: a task and the departure check turn off and on, the check is never changed")
    func taskSwitches() async throws {
        let mock = fixedMock()
        let off = try await mock.send(Routes.Location.setTaskEnabled("2026-11-24-arrosage", false))
        #expect(!off.task.isEnabled)
        let departure = try await mock.send(Routes.Location.setTaskEnabled("departure", false))
        #expect(departure.task.isBuiltin && !departure.task.isEnabled)
        let tasks = try await mock.send(Routes.Location.tasks()).tasks
        #expect(tasks.filter { !$0.isEnabled }.map(\.id) == ["departure", "2026-11-24-arrosage"])
        await #expect(throws: APIError.notFound) {
            try await mock.send(Routes.Location.deleteTask("departure", rev: nil))
        }
    }

    @Test("Follow-ups: the day moves with the wait, an asked one waits again, a closed one only drops")
    func followUps() async throws {
        let mock = fixedMock()
        let list = try await mock.send(Routes.FollowUps.list()).followups
        #expect(list.map(\.status) == [.waitingSend, .waitingReply, .asked, .answered])
        #expect(list[2].subject == "Fuite au parking **niveau -2** <urgent>")

        let later = try await mock.send(Routes.FollowUps.change("8", .days(7))).followup
        #expect(later.days == 7 && later.due == LocalDay(year: 2026, month: 12, day: 1))
        let again = try await mock.send(Routes.FollowUps.change("7", .due(LocalDay(year: 2026, month: 11, day: 28)))).followup
        #expect(again.status == .waitingReply && again.due == LocalDay(year: 2026, month: 11, day: 28))
        let unsent = try await mock.send(Routes.FollowUps.change("9", .days(3))).followup
        #expect(unsent.days == 3 && unsent.due == nil)
        await #expect(throws: APIError.invalid(field: "due", detail: "The day to ask is known once the email is sent: send days.")) {
            try await mock.send(Routes.FollowUps.change("9", .due(LocalDay(year: 2026, month: 12, day: 3))))
        }
        await #expect(throws: APIError.server(status: 409, code: "closed", detail: "This follow-up is over: it waits for nothing more.")) {
            try await mock.send(Routes.FollowUps.change("5", .days(2)))
        }
        let dropped = try await mock.send(Routes.FollowUps.change("8", .drop)).followup
        #expect(dropped.status == .dropped && dropped.closedAt != nil)
        #expect(try await mock.send(Routes.FollowUps.change("5", .drop)).followup.status == .answered)

        let settings = try await mock.send(Routes.FollowUps.updateSettings(FollowUpSettingsUpdate(enabled: false)))
        #expect(settings == FollowUpSettings(enabled: false, defaultDays: 5))
        #expect(try await mock.send(Routes.FollowUps.settings()) == settings)
        await #expect(throws: APIError.invalid(field: "default_days", detail: "default_days is a whole number of days, 1 to 30.")) {
            try await mock.send(Routes.FollowUps.updateSettings(FollowUpSettingsUpdate(defaultDays: 31)))
        }
    }

    @Test("Portrait: adopted only with the rev shown, lines dropped and reworded, facts reworded and forgotten")
    func portrait() async throws {
        let mock = fixedMock()
        let page = try await mock.send(Routes.Portrait.page())
        let waiting = try #require(page.portrait?.waiting)
        #expect(page.portrait?.adopted?.sections.count == 5 && page.toKeep.count == 1)
        #expect(page.memory?.facts.count == 8 && page.guesses?.cameTrue == 13)

        await #expect(throws: APIError.self) { try await mock.send(Routes.Portrait.adopt(PortraitAdoption(rev: "old"))) }
        let first = waiting.sections[0].items[0].id
        let second = waiting.sections[0].items[1].id
        let adopted = try await mock.send(Routes.Portrait.adopt(PortraitAdoption(rev: waiting.rev, drop: [first], edits: [second: "Le matin, tôt"])))
        #expect(adopted.portrait?.waiting == nil)
        #expect(adopted.portrait?.adopted?.sections.first?.items.map(\.text) == ["Le matin, tôt"])
        #expect(adopted.portrait?.adopted?.since == LocalDay(year: 2026, month: 11, day: 26))

        let line = try #require(adopted.portrait?.adopted?.sections.last?.items.last)
        let forgotten = try await mock.send(Routes.Portrait.forgetLine(line.id))
        #expect(forgotten.portrait?.adopted?.sections.flatMap(\.items).contains(line) == false)
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Portrait.forgetLine(line.id)) }
        #expect(try await mock.send(Routes.Portrait.forgetAdopted()).portrait?.adopted == nil)

        let fact = try #require(page.memory?.facts.first)
        let reworded = try await mock.send(Routes.Portrait.rewordFact(fact.id, text: "A deux chats"))
        #expect(reworded.memory?.facts.first?.text == "A deux chats" && reworded.memory?.facts.first?.id != fact.id)
        await #expect(throws: APIError.invalid(field: "text", detail: "Never keep passwords, keys or tokens in memory.")) {
            try await mock.send(Routes.Portrait.rewordFact(try #require(reworded.memory?.facts.first?.id), text: "Le mot de passe du Wi-Fi"))
        }
        let after = try await mock.send(Routes.Portrait.forgetFact(try #require(reworded.memory?.facts.first?.id)))
        #expect(after.memory?.facts.count == 7)
    }

    @Test("Dreams: last night and the nights before; a fact kept reaches the memory, an answer is kept")
    func dreams() async throws {
        let mock = fixedMock()
        let page = try await mock.send(Routes.Dreams.page())
        let last = try #require(page.lastNight)
        #expect(page.nights.count == 4 && page.ideas && last.proposal != nil && last.idea != nil)
        #expect(page.nights[1].text == nil && page.nights[1].idea?.answer == .kept)

        let kept = try await mock.send(Routes.Dreams.answerFact(last.night, last.facts[0].id, .kept)).night
        #expect(kept.facts[0].answer == .kept)
        let portrait = try await mock.send(Routes.Portrait.page())
        #expect(portrait.toKeep.isEmpty && portrait.memory?.facts.last?.text == last.facts[0].text)
        await #expect(throws: APIError.server(status: 409, code: "answered", detail: "This fact was already answered.")) {
            try await mock.send(Routes.Dreams.answerFact(last.night, last.facts[0].id, .dropped))
        }
        #expect(try await mock.send(Routes.Dreams.answerDream(last.night, .dropped)).night.answer == .dropped)
        #expect(try await mock.send(Routes.Dreams.answerIdea(last.night, .kept)).night.idea?.answer == .kept)
        #expect(try await mock.send(Routes.Dreams.page()).lastNight?.answer == .dropped)
        await #expect(throws: APIError.notFound) {
            try await mock.send(Routes.Dreams.answerDream(page.nights[1].night, .kept))
        }
        await #expect(throws: APIError.notFound) {
            try await mock.send(Routes.Dreams.answerIdea(page.nights[2].night, .kept))
        }
    }

    @Test("Sentinel: rules switch, devices are marked, labelled and forgotten, a MAC in any spelling")
    func sentinel() async throws {
        let mock = fixedMock()
        let overview = try await mock.send(Routes.Sentinel.overview())
        #expect(overview.rules.map(\.id) == ["new_device", "motion_away", "batteries"])
        #expect(overview.rules[1].missing == .presence && !overview.rules[1].available)
        #expect(overview.alerts.count == 2 && overview.away == false)
        #expect(try await mock.send(Routes.Sentinel.setRule("batteries", enabled: true)).rule.enabled)
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Sentinel.setRule("nope", enabled: true)) }

        var devices = try await mock.send(Routes.Sentinel.devices()).devices
        #expect(devices.map(\.status) == [.new, .flagged, .known, .known])
        let known = try await mock.send(
            Routes.Sentinel.updateDevice("bb-00-00-00-00-09", NetworkDeviceUpdate(status: .known, label: "Téléphone de Léa"))).device
        #expect(known.status == .known && known.shownName == "Téléphone de Léa")
        let cleared = try await mock.send(Routes.Sentinel.updateDevice("BB:00:00:00:00:09", NetworkDeviceUpdate(label: ""))).device
        #expect(cleared.label == nil && cleared.shownName == "Pixel de Léa")
        await #expect(throws: APIError.invalid(field: "status", detail: "status must be one of: known, flagged.")) {
            try await mock.send(Routes.Sentinel.updateDevice("BB:00:00:00:00:09", NetworkDeviceUpdate(status: .new)))
        }
        _ = try await mock.send(Routes.Sentinel.forgetDevice("BB:00:00:00:00:0C"))
        _ = try await mock.send(Routes.Sentinel.forgetDevice("BB:00:00:00:00:0C"))
        devices = try await mock.send(Routes.Sentinel.devices()).devices
        #expect(devices.map(\.mac) == ["AA:00:00:00:00:01", "BB:00:00:00:00:09", "AA:00:00:00:00:02"])
        await #expect(throws: APIError.notFound) {
            try await mock.send(Routes.Sentinel.updateDevice("BB:00:00:00:00:0C", NetworkDeviceUpdate(status: .known)))
        }
    }

    @Test("Standing approvals: a declined pattern granted from the app, revoked, the threshold kept in 2...10")
    func autonomy() async throws {
        let mock = fixedMock()
        let overview = try await mock.send(Routes.Autonomy.overview())
        #expect(overview.grants.map(\.id) == ["g_3f9a1c2b", "g_7c1e5d20"])
        #expect(overview.counting.first?.count == 2 && overview.declined.count == 1)
        #expect(overview.eligible.filter { !$0.available }.map(\.tool) == ["qonto_holding_attach_file"])

        let declined = try #require(overview.declined.first)
        let granted = try await mock.send(Routes.Autonomy.grant(GrantForm(tool: declined.tool, pattern: declined.pattern))).grant
        #expect(granted.rule == declined.rule && granted.source == .app && granted.uses == 0)
        let same = try await mock.send(
            Routes.Autonomy.grant(GrantForm(tool: "move_email", pattern: ["account": "Gmail", "folder": "Newsletters"]))).grant
        #expect(same.id == granted.id)
        await #expect(throws: APIError.invalid(field: "tool", detail: "tool must be one of: move_email, flag_email, qonto_attach_file, qonto_holding_attach_file, complete_reminder.")) {
            try await mock.send(Routes.Autonomy.grant(GrantForm(tool: "send_email", pattern: [:])))
        }
        var after = try await mock.send(Routes.Autonomy.overview())
        #expect(after.declined.isEmpty && after.grants.count == 3)

        _ = try await mock.send(Routes.Autonomy.revoke(granted.id))
        _ = try await mock.send(Routes.Autonomy.revoke(granted.id))
        after = try await mock.send(Routes.Autonomy.overview())
        #expect(after.grants.count == 2 && after.declined.map(\.rule) == [declined.rule])

        let settings = try await mock.send(Routes.Autonomy.updateSettings(AutonomySettingsUpdate(threshold: 5)))
        #expect(settings == AutonomySettings(enabled: true, threshold: 5))
        #expect(try await mock.send(Routes.Autonomy.settings()) == settings)
        await #expect(throws: APIError.invalid(field: "threshold", detail: "threshold must be a whole number from 2 to 10.")) {
            try await mock.send(Routes.Autonomy.updateSettings(AutonomySettingsUpdate(threshold: 11)))
        }
    }

    @Test("Mails: a rule paused and deleted, an offer accepted, an action undone once")
    func mailAutomations() async throws {
        let mock = fixedMock()
        let page = try await mock.send(Routes.MailAutomations.rules())
        #expect(page.applying && page.rules.count == 4 && page.offers.map(\.id) == ["o_5e2c90ab14f7"])
        #expect(page.rules.first?.sender == "sam@example.com" && page.rules.first?.last?.subject == "Loyer de novembre")
        #expect(page.rules.filter { !$0.enabled }.map(\.id) == ["g_9a4d7e01"])
        #expect(page.rules.last?.kind == .flag)

        let paused = try await mock.send(Routes.MailAutomations.setEnabled("g_3f9a1c2b", false)).rule
        #expect(!paused.enabled)
        _ = try await mock.send(Routes.MailAutomations.delete("g_c2d81f6a"))
        _ = try await mock.send(Routes.MailAutomations.delete("g_c2d81f6a"))
        await #expect(throws: APIError.notFound) {
            try await mock.send(Routes.MailAutomations.setEnabled("g_c2d81f6a", true))
        }

        let made = try await mock.send(Routes.MailAutomations.answer(offer: "o_5e2c90ab14f7", accept: true)).rule
        #expect(made?.sender == "jo@example.com" && made?.folder == "Locataires/Jo Park")
        let after = try await mock.send(Routes.MailAutomations.rules())
        #expect(after.offers.isEmpty && after.rules.count == 4 && after.rules.first?.id == made?.id)

        let activity = try await mock.send(Routes.MailAutomations.activity())
        #expect(activity.days == 30 && activity.activity.map(\.undoable) == [true, false, true, false])
        let undone = try await mock.send(Routes.MailAutomations.undo("a_0c4f9e2d1b")).action
        #expect(undone.isUndone && !undone.undoable)
        await #expect(throws: APIError.server(status: 409, code: "not_undoable", detail: "This one can't be undone from here.")) {
            try await mock.send(Routes.MailAutomations.undo("a_0c4f9e2d1b"))
        }
        let sent = await mock.recordedRequests().last { $0.path.hasSuffix("/undo") }
        #expect(sent?.query["lang"] == "fr")
    }

    @Test("Watches: listed, opened and seen, made once per key, changed, paused and deleted")
    func watches() async throws {
        let mock = fixedMock()
        let page = try await mock.send(Routes.Watches.list())
        #expect(page.watches.count == 6 && page.sites.first?.key == "any" && page.limits.watches == 30)
        #expect(page.watches.map(\.status) == [.ok, .ok, .ok, .ok, .paused, .needsComputer])
        let bike = try #require(page.watches.first)
        #expect(bike.best?.price != nil && bike.newCount == 2 && bike.change?.amount ?? 0 < 0)

        let detail = try await mock.send(Routes.Watches.detail(bike.id)).watch
        #expect(detail.groups.count == bike.offerCount && detail.history.count > 1)
        #expect(detail.groups.contains { $0.offers.count > 1 })
        #expect(detail.offers.contains { $0.isNew } && detail.offers.allSatisfy { $0.url?.scheme == "https" })
        let seen = try await mock.send(Routes.Watches.seen(bike.id)).watch
        #expect(seen.newCount == 0)
        #expect(try await mock.send(Routes.Watches.detail(bike.id)).watch.offers.allSatisfy { !$0.isNew })

        let input = WatchInput(
            query: "Peugeot e-208", kind: .car, criteria: WatchCriteria(maxPrice: 18000, currency: "EUR", condition: .used),
            sites: ["any"], every: "day", alerts: WatchAlerts(dropPercent: 5))
        let made = try await mock.send(Routes.Watches.create(input, idempotencyKey: "k-watch")).watch
        let again = try await mock.send(Routes.Watches.create(input, idempotencyKey: "k-watch")).watch
        #expect(made.id == again.id && made.summary.name == "Peugeot e-208" && made.summary.status == .pending)
        #expect(made.criteria.maxPrice == 18000 && made.alerts.dropPercent == 5)
        #expect(try await mock.send(Routes.Watches.list()).watches.count == 7)

        await #expect(throws: APIError.invalid(field: "query", detail: "query is required: what to look for.")) {
            try await mock.send(Routes.Watches.create(WatchInput(query: " ", sites: ["any"])))
        }

        let renamed = try await mock.send(Routes.Watches.update(made.id, WatchInput(name: "e-208"))).watch
        #expect(renamed.summary.name == "e-208" && renamed.summary.query == "Peugeot e-208")
        let paused = try await mock.send(Routes.Watches.setPaused(made.id, true)).watch
        #expect(paused.summary.paused && paused.summary.status == .paused && paused.summary.nextRun == nil)
        _ = try await mock.send(Routes.Watches.delete(made.id))
        _ = try await mock.send(Routes.Watches.delete(made.id))
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Watches.detail(made.id)) }
    }

    @Test("Goals: listed with the week, made once per key, changed, refused and deleted")
    func goals() async throws {
        let mock = fixedMock()
        let page = try await mock.send(Routes.Goals.list())
        #expect(page.goals.count == 5 && page.catalog.offered == [.sessions, .steps, .activeMinutes, .mealDays, .weightKg])
        #expect(page.goals.map(\.status) == [.onTrack, .behind, .onTrack, .done, .unknown])

        let activity = try await mock.send(Routes.Goals.activity())
        #expect(activity.week.days.count == 7 && activity.week.days.first?.date == activity.week.first)
        #expect(activity.week.days.filter(\.future).allSatisfy { $0.steps == nil && $0.sessions == nil })
        #expect(activity.week.days.contains { !$0.future && $0.steps != nil })

        let input = GoalInput(metric: .steps, period: .week, target: 9000, label: " Walk   more ")
        let made = try await mock.send(Routes.Goals.create(input, idempotencyKey: "k-goal")).goal
        let again = try await mock.send(Routes.Goals.create(input, idempotencyKey: "k-goal")).goal
        #expect(made.id == again.id && made.label == "Walk more" && made.period == .week)
        #expect(try await mock.send(Routes.Goals.list()).goals.count == 6)

        await #expect(throws: APIError.invalid(field: "period", detail: "weight_kg is a target to reach: it has no period.")) {
            try await mock.send(Routes.Goals.create(GoalInput(metric: .weightKg, period: .week, target: 70)))
        }
        await #expect(throws: APIError.invalid(field: "target", detail: "target must be between 500 and 100000.")) {
            try await mock.send(Routes.Goals.create(GoalInput(metric: .steps, period: .month, target: 5)))
        }

        let changed = try await mock.send(Routes.Goals.update(made.id, GoalInput(period: .month, target: 10_000, label: ""))).goal
        #expect(changed.period == .month && changed.target == 10_000 && changed.label == nil)
        _ = try await mock.send(Routes.Goals.delete(made.id))
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Goals.delete(made.id)) }
    }

    @Test("Projects: listed, a plan made once per key, its drafts validated into reminders, then done")
    func projects() async throws {
        let mock = fixedMock()
        let page = try await mock.send(Routes.Projects.list())
        #expect(page.plans.count == 3 && page.goals.count == 5)

        let input = PlanInput.new(
            title: " Trip   to Rome ", notes: "", space: .perso,
            steps: [StepInput(title: "Book the train", on: "2027-01-10"), StepInput(title: "Pack", on: "2027-01-05")])
        let made = try await mock.send(Routes.Projects.create(input, idempotencyKey: "k-plan")).project
        let again = try await mock.send(Routes.Projects.create(input, idempotencyKey: "k-plan")).project
        #expect(made.id == again.id && made.title == "Trip to Rome")
        #expect(made.steps.map(\.title) == ["Pack", "Book the train"] && made.progress.drafts == 2)
        #expect(try await mock.send(Routes.Projects.list()).plans.count == 4)

        await #expect(throws: APIError.invalid(field: "title", detail: "title is required.")) {
            try await mock.send(Routes.Projects.create(PlanInput.new(title: " ", notes: "", space: nil, steps: [])))
        }
        await #expect(throws: APIError.invalid(field: "on", detail: "on must be \"YYYY-MM-DD\" or \"YYYY-MM-DD HH:MM\".")) {
            try await mock.send(Routes.Projects.create(PlanInput.new(title: "x", notes: "", space: nil, steps: [StepInput(title: "a", on: "soon")])))
        }

        let first = try #require(made.steps.first)
        let shown = try #require(try await mock.send(Routes.Projects.list()).plans.first { $0.id == made.id })
        let shownFirst = try #require(shown.steps.first { $0.id == first.id })
        #expect(shownFirst.digest != nil && shown.digest != nil)
        // A plan edited after it was shown (its notes flow into every reminder): the go is refused.
        _ = try await mock.send(Routes.Projects.update(made.id, PlanInput(notes: "Changed after it was shown")))
        await #expect(throws: APIError.server(status: 409, code: "steps_changed", detail: "The steps changed since they were shown: nothing was made.")) {
            try await mock.send(Routes.Projects.validate(made.id, ValidateInput(validating: [shownFirst], of: shown)))
        }
        let current = try #require(try await mock.send(Routes.Projects.list()).plans.first { $0.id == made.id })
        let currentFirst = try #require(current.steps.first { $0.id == first.id })
        let validated = try await mock.send(Routes.Projects.validate(made.id, ValidateInput(validating: [currentFirst], of: current))).project
        #expect(validated.progress.validated == 1 && validated.progress.drafts == 1)
        #expect(validated.steps.first { $0.id == first.id }?.reminder != nil)
        await #expect(throws: APIError.invalid(field: "step_ids", detail: "One of the steps is not in this project.")) {
            try await mock.send(Routes.Projects.validate(made.id, ValidateInput(stepIds: ["s00000000"])))
        }

        let kept = try await mock.send(Routes.Projects.update(made.id, PlanInput(steps: []))).project
        #expect(kept.steps.map(\.id) == [first.id])

        let done = try await mock.send(Routes.Projects.finishStep(made.id, step: first.id)).project
        #expect(done.progress.done == 1)
        await #expect(throws: APIError.invalid(field: "step", detail: "Only a validated step can be marked done.")) {
            try await mock.send(Routes.Projects.finishStep(made.id, step: "s00000000"))
        }

        _ = try await mock.send(Routes.Projects.delete(made.id))
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Projects.delete(made.id)) }
    }

    @Test("Reminders: validation and the If-Match conflict")
    func reminderErrors() async throws {
        let mock = fixedMock()
        await #expect(throws: APIError.invalid(field: "title", detail: "title is required")) {
            try await mock.send(Routes.Reminders.create(ReminderForm(title: " ", on: "2026-11-27")))
        }
        await #expect(throws: APIError.invalid(field: "until", detail: "until is before on")) {
            try await mock.send(Routes.Reminders.create(ReminderForm(title: "t", on: "2026-11-27", until: "2026-11-20")))
        }
        do {
            _ = try await mock.send(
                Routes.Reminders.update(
                    "2026-11-22-assurance-auto", ReminderForm(title: "Mon brouillon", on: "2026-11-27"), rev: "stale"))
            Issue.record("expected a 412")
        } catch {
            let current = try #require(error.currentItem(as: Reminder.self))
            #expect(current.title == "Renouveler l'assurance auto")
        }
        let ok = try await mock.send(
            Routes.Reminders.update(
                "2026-11-22-assurance-auto", ReminderForm(title: "Passeport", on: "2026-11-30"), rev: "d8e52c97aaedd0d9f92c79e97cbe516d86b74099"))
        #expect(ok.reminder.title == "Passeport")
        #expect(ok.reminder.rev != "d8e52c97aaedd0d9f92c79e97cbe516d86b74099")
    }

    @Test("A repeated creating POST with the same key replays the first answer")
    func idempotentReplay() async throws {
        let mock = fixedMock()
        let draft = NewHandoff(title: "Finir l'export", goal: "g", nextSteps: "n")
        let first = try await mock.send(Routes.Handoffs.create(draft, idempotencyKey: "k-1"))
        let again = try await mock.send(Routes.Handoffs.create(draft, idempotencyKey: "k-1"))
        #expect(first == again)
        let list = try await mock.send(Routes.Handoffs.list())
        #expect(list.handoffs.filter { $0.title == "Finir l'export" }.count == 1)
        #expect(first.handoff.body.contains("## Next steps\nn"))
    }

    @Test("Handoffs: a plain note is launched on a computer, signed; a run under way is not")
    func handoffLaunch() async throws {
        let mock = fixedMock()
        let salon = "2026-11-24-salon-ideas"
        let later = try await mock.send(Routes.Handoffs.launch(salon, HandoffLaunch(for: "mac", run: "2026-12-24 07:00"), rev: nil)).handoff
        #expect(later.run == "2026-12-24 07:00" && later.scope == .read && later.signed && later.launchable)
        let now = try await mock.send(Routes.Handoffs.launch(salon, HandoffLaunch(for: "windows", run: "now", scope: .push), rev: nil)).handoff
        #expect(now.for == "windows" && now.run == "now" && now.scope == .push && !now.launchable && !now.editable)
        await #expect(throws: APIError.runsByItself) {
            try await mock.send(Routes.Handoffs.launch(salon, HandoffLaunch(for: "mac"), rev: nil))
        }
        await #expect(throws: APIError.runsByItself) {
            try await mock.send(Routes.Handoffs.launch("2026-11-26-fix-the-importer", HandoffLaunch(for: "mac"), rev: nil))
        }
        await #expect(throws: APIError.invalid(field: "for", detail: "A handoff that runs by itself names its computer (for).")) {
            try await mock.send(Routes.Handoffs.launch("2026-11-25-payments-review", HandoffLaunch(for: nil, run: "now"), rev: nil))
        }
    }

    @Test("Handoffs: a plain note is copied for a second repo; a run a computer signed is not")
    func handoffCopy() async throws {
        let mock = fixedMock()
        let salon = "2026-11-24-salon-ideas"
        let copy = try await mock.send(Routes.Handoffs.copy(salon, HandoffCopy(repo: "sam/lineup-db"))).handoff
        #expect(copy.id != salon && copy.repo == "sam/lineup-db" && copy.state == .open)
        #expect(copy.body.contains("Copie de \(salon) pour le dépôt sam/lineup-db"))
        #expect(try await mock.send(Routes.Handoffs.repos()).repos.contains("sam/lineup-db"))
        do {
            _ = try await mock.send(Routes.Handoffs.copy("2026-11-26-fix-the-importer", HandoffCopy(repo: "o/r")))
            Issue.record("expected not_copyable")
        } catch {
            guard case .server(409, "not_copyable"?, _) = error else {
                Issue.record("unexpected \(error)")
                return
            }
        }
    }

    @Test("Handoffs: only a run the hub signed that came back takes another scope")
    func handoffRescope() async throws {
        let mock = fixedMock()
        // Signed by a computer, waiting for an answer: that computer changes it, not the hub.
        let importer = "2026-11-26-fix-the-importer"
        do {
            _ = try await mock.send(Routes.Handoffs.rescope(importer, HandoffRescope(scope: .ops), rev: nil))
            Issue.record("expected not_rescopable")
        } catch {
            guard case .server(409, "not_rescopable"?, _) = error else {
                Issue.record("unexpected \(error)")
                return
            }
        }
        await #expect(throws: APIError.notFound) {
            try await mock.send(Routes.Handoffs.rescope("2026-11-20-release-notes", HandoffRescope(scope: .ops), rev: nil))
        }
    }

    @Test("Handoffs: run notes are not edited, a reply is added and never queues the run again")
    func handoffs() async throws {
        let mock = fixedMock()
        await #expect(throws: APIError.runsByItself) {
            try await mock.send(Routes.Handoffs.update("2026-11-26-fix-the-importer", HandoffEdit(title: "t", body: "b"), rev: nil))
        }
        let before = try await mock.send(Routes.Handoffs.get("2026-11-26-fix-the-importer")).handoff
        let replied = try await mock.send(Routes.Handoffs.reply("2026-11-26-fix-the-importer", text: "La première\noption."))
        #expect(replied.handoff.status == before.status)
        #expect(replied.handoff.ended == before.ended)
        #expect(replied.handoff.waitsForYou == before.waitsForYou)
        #expect(replied.handoff.signed == false)
        #expect(replied.handoff.body.contains("## Replies\n\n- 2026-11-26 15:30 · iphone: La première option."))
        let key = try #require(Routes.Handoffs.reply("x", text: "y").idempotencyKey)
        #expect(!key.isEmpty)
        let done = try await mock.send(Routes.Handoffs.done("2026-11-25-payments-review"))
        #expect(done.handoff.state == .done)
        #expect(try await mock.send(Routes.Handoffs.list()).handoffs.allSatisfy { $0.state == .open })
        let draft = try await mock.send(
            Routes.Handoffs.draft(HandoffDraftRequest(about: .init(kind: .pr, id: "widgets-412-117f2240"), mode: .fix, scope: .edit)))
        #expect(draft.branch == "fix/importer/paris-dates")
        #expect(draft.whereItStands.contains("> Could you rename"))
    }

    @Test("Handoffs: sending one to Assistant starts one job, recorded on the note")
    func sendToAssistant() async throws {
        let mock = fixedMock()
        let sent = try await mock.send(Routes.Handoffs.sendToAssistant("2026-11-25-payments-review"))
        #expect(sent.started && sent.handoff.assistantJob == sent.job)
        #expect(sent.handoff.body.hasSuffix("iphone: Envoyé à l’assistant\u{202F}: job \(sent.job)\n"))
        let again = try await mock.send(Routes.Handoffs.sendToAssistant("2026-11-25-payments-review"))
        #expect(!again.started && again.job == sent.job)
        await #expect(throws: APIError.runsByItself) {
            try await mock.send(Routes.Handoffs.sendToAssistant("2026-11-26-fix-the-importer"))
        }
        await #expect(throws: APIError.server(status: 409, code: "needs_repo", detail: "This handoff names no repo.")) {
            try await mock.send(Routes.Handoffs.sendToAssistant("2026-11-24-salon-ideas"))
        }
        #expect(Routes.Handoffs.sendToAssistant("x", idempotencyKey: "k-3").idempotencyKey == "k-3")
    }

    @Test("Dev: ack and park clear attention, host actions refuse Work")
    func dev() async throws {
        let mock = fixedMock()
        let before = try await mock.send(Routes.overview()).counts.attention
        let acked = try await mock.send(Routes.Dev.ack(pr: "widgets-412-117f2240", AckRequest(note: "vu")))
        #expect(acked.pr.attention == false)
        #expect(acked.pr.ack?.note == "vu")
        #expect(try await mock.send(Routes.overview()).counts.attention == before - 1)
        let unacked = try await mock.send(Routes.Dev.unack(pr: "widgets-412-117f2240"))
        #expect(unacked.pr.attention && unacked.pr.tone == .attention)

        let parked = try await mock.send(Routes.Dev.park(pr: "widgets-412-117f2240", why: "plus tard"))
        #expect(parked.pr.tone == .quiet && parked.pr.attention == false)

        await #expect(throws: APIError.hostUnreachable) { try await mock.send(Routes.Dev.approve(pr: "shop-api-77-4dfef293")) }
        // As GitHub through the hub: 409 host_refused, with its reason.
        do {
            _ = try await mock.send(Routes.Dev.merge(pr: "widgets-413-dd18ed08"))
            Issue.record("merged a PR that is not ready")
        } catch {
            if case .hostRefused(let detail) = error {
                #expect(detail.hasPrefix("Not ready to merge: GitHub shows it waiting for"))
            } else {
                Issue.record("\(error)")
            }
        }
        let merged = try await mock.send(Routes.Dev.merge(pr: "widgets-433-f14854f9", method: .squash))
        #expect(merged.pr.status == .merged)
        #expect(merged.pr.canMerge == false)

        let tracked = try await mock.send(Routes.Dev.track(review: "acme-gadgets-78"))
        #expect(tracked.pr.note == "review requested")
        #expect(try await mock.send(Routes.Dev.activity()).reviews.count == 1)

        #expect(try await mock.send(Routes.Dev.ackAll(repo: "shop-api", host: .github)).prs.isEmpty)
        let all = try await mock.send(Routes.Dev.ackAll(repo: "shop-api", host: .ado))
        #expect(all.prs.map(\.id) == ["shop-api-77-4dfef293", "shop-api-79-4c67ba3c", "shop-api-80-6076d2f9"])

        _ = try await mock.send(Routes.Dev.dismissIssues(repo: "acme/widgets"))
        #expect(try await mock.send(Routes.Dev.activity()).issues.isEmpty)
    }

    /// The fixtures' runs all ended hours ago: one of them succeeds now, so it is news.
    private func mockWithRunNews() async throws -> (MockHubClient, Build) {
        let mock = fixedMock()
        let run = try #require(try await mock.send(Routes.Dev.activity()).builds.first { $0.status == .succeeded })
        await mock.server.edit { db in
            let now = db.clock.now
            for index in db.dev.builds.indices where db.dev.builds[index].id == run.id {
                db.dev.builds[index].ended = now.addingTimeInterval(-600)
                db.dev.builds[index].ack = nil
            }
        }
        return (mock, run)
    }

    @Test("Dev: \"Tout marquer lu\" reads the news' PRs and issues, acks its runs, skips unknown ids")
    func newsRead() async throws {
        let (mock, _) = try await mockWithRunNews()
        let news = try await mock.send(Routes.overview()).news
        let ids = { (kind: AttentionKind) in news.filter { $0.kind == kind }.map(\.itemID) }
        let (prs, issues, builds) = (ids(.pr), ids(.issue), ids(.build))
        #expect(!prs.isEmpty && !issues.isEmpty && !builds.isEmpty, "the fixtures' news holds each kind")

        let read = try await mock.send(
            Routes.Dev.markNewsRead(NewsReadRequest(prs: prs + ["nope"], issues: issues, builds: builds)))
        #expect(read.prs.map(\.id) == prs, "an unknown id is skipped")
        #expect(read.prs.allSatisfy { $0.unread == 0 && $0.changes.isEmpty })
        #expect(read.issues.map(\.id) == issues)
        #expect(read.builds.map(\.id) == builds)
        #expect(read.builds.allSatisfy { $0.ack != nil })

        let after = try await mock.send(Routes.overview()).news
        #expect(!after.contains { [.pr, .issue, .build].contains($0.kind) }, "only handoffs and the like are left")
        #expect(after.count == news.count - prs.count - issues.count - builds.count)

        await #expect(throws: APIError.invalid(field: "builds", detail: "a list of at most 100 ids")) {
            try await mock.send(Routes.Dev.markNewsRead(NewsReadRequest(builds: (0...100).map { "b\($0)" })))
        }
    }

    @Test("Dev: a merged PR's read ends its record; a succeeded run acked leaves the news")
    func readEndsMergedPR() async throws {
        let (mock, run) = try await mockWithRunNews()
        let news = try await mock.send(Routes.overview()).news
        let ended = try #require(news.first { $0.kind == .pr && ($0.reason == .merged || $0.reason == .closed) })
        _ = try await mock.send(Routes.Dev.markRead(pr: ended.itemID))
        #expect(try await !mock.send(Routes.Dev.activity()).prs.contains { $0.id == ended.itemID })

        let row = try #require(news.first { $0.kind == .build && $0.itemID == run.id })
        _ = try await mock.send(Routes.Dev.ack(build: row.itemID))
        #expect(try await !mock.send(Routes.overview()).news.contains { $0.id == row.id })
    }

    @Test("Tasks: skip a repeating task, cancel a one-off, move a space")
    func tasks() async throws {
        let mock = fixedMock()
        let skipped = try await mock.send(Routes.Tasks.skip("2026-11-01-journal")).task
        #expect(skipped.done == "2026-11-26")
        #expect(skipped.state == .later)
        #expect(skipped.next == "2026-11-27 21:30", "today's 21:30 run is skipped")
        #expect(try await mock.send(Routes.Tasks.cancel("2026-11-26-gateau")).task.state == .past)
        #expect(try await mock.send(Routes.Tasks.setSpace("2026-11-02-veille", .perso)).task.space == .perso)
        #expect(try await mock.send(Routes.overview()).today.tasks.map(\.id) == ["2026-11-01-briefing", "2026-11-01-colis", "2026-11-01-meteo"])
    }

    @Test("Editing, snoozing and restoring a reminder recompute its next time and state")
    func reminderNext() async throws {
        let mock = fixedMock()
        let today = try await mock.send(Routes.overview()).today.remindersLater.map(\.id)
        #expect(today == ["2026-11-24-sortir-les-poubelles"])

        let moved = try await mock.send(
            Routes.Reminders.update(
                "2026-11-24-sortir-les-poubelles", ReminderForm(title: "Préparer la démo", on: "2026-11-30 09:00"), rev: nil))
        #expect(moved.reminder.next == nil, "a one-off has no next (docs §6.1)")
        #expect(moved.reminder.state == .later)
        #expect(try await mock.send(Routes.overview()).today.remindersLater.isEmpty)

        let repeating = try await mock.send(
            Routes.Reminders.update(
                "2026-11-24-sortir-les-poubelles",
                ReminderForm(title: "Démo", on: "2026-11-20 10:00", every: "weekday", times: ["10:00", "17:00"]), rev: nil))
        #expect(repeating.reminder.state == .due, "10:00 has passed today and it is not done")
        #expect(repeating.reminder.next == "2026-11-26 17:00")

        _ = try await mock.send(Routes.Reminders.done("2026-11-26-xcode"))
        let restored = try await mock.send(Routes.Reminders.restore("2026-11-26-xcode"))
        #expect(restored.reminder.state == .later)
        #expect(restored.reminder.next == nil)

        let snoozed = try await mock.send(Routes.Reminders.snooze("2026-11-26-xcode", until: "2026-11-26"))
        #expect(snoozed.reminder.state == .due)
        #expect(snoozed.reminder.next == nil)
    }

    @Test("Tasks are read against now: at 23:50 the evening runs are due and next moves to tomorrow")
    func tasksAtNight() throws {
        let paris = MockClock(.fixed(Fixtures.now)).calendar
        let night = try #require(paris.date(from: DateComponents(year: 2026, month: 11, day: 26, hour: 23, minute: 50)))
        let db = MockDatabase(clock: MockClock(.fixed(night)), empty: false)
        let journal = try #require(db.tasks.first { $0.id == "2026-11-01-journal" })
        #expect(journal.state == .due)
        #expect(journal.next == "2026-11-27 21:30")
        let watch = try #require(db.tasks.first { $0.id == "2026-11-02-veille" })
        #expect(watch.state == .later)
        #expect(watch.next == "2026-11-30 07:30")
    }

    @Test("Sessions: filters, paging, search marks and transcript anchors")
    func sessions() async throws {
        let mock = fixedMock()
        let windows = try await mock.send(Routes.Sessions.list(Routes.Sessions.Filter(machine: "windows")))
        #expect(windows.sessions.count == 2)
        let page = try await mock.send(Routes.Sessions.list(limit: 4))
        #expect(page.sessions.count == 4)
        #expect(page.nextCursor == "4")
        let rest = try await mock.send(Routes.Sessions.list(limit: 4, cursor: page.nextCursor))
        #expect(rest.sessions.count == 3 && rest.nextCursor == nil)

        let search = try await mock.send(Routes.Sessions.search("importer"))
        #expect(search.results.first?.session.id == "3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f")
        #expect(search.results.first?.hits.isEmpty == true, "a title match brings no hit: the row shows the title")
        let words = try await mock.send(Routes.Sessions.search("dates"))
        #expect(words.results.first?.hits.first?.snippet.contains("«dates»") == true)
        let titles = try await mock.send(Routes.Sessions.search("importer", in: .titles))
        #expect(!titles.results.isEmpty && titles.results.allSatisfy(\.hits.isEmpty) && titles.totalMessages == 0)
        #expect(search.results.allSatisfy { $0.hits.count <= 3 })
        let accents = try await mock.send(Routes.Sessions.search("deploiement"))
        #expect(accents.results.first?.hits.first?.snippet.contains("«déploiement»") == true)

        let id = "3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f"
        let after = try await mock.send(Routes.Sessions.messages(id, anchor: .after(10), limit: 3))
        #expect(after.messages.map(\.index) == [11, 12, 13])
        let before = try await mock.send(Routes.Sessions.messages(id, anchor: .before(5), limit: 2))
        #expect(before.messages.map(\.index) == [3, 4])
        let around = try await mock.send(Routes.Sessions.messages(id, anchor: .around(9), limit: 4))
        #expect(around.messages.map(\.index) == [7, 8, 9, 10])
        #expect(around.total == 15)
        await #expect(throws: APIError.invalid(field: "q", detail: "q is 1 to 200 characters")) {
            try await mock.send(Routes.Sessions.search(" "))
        }
        await #expect(throws: APIError.invalid(field: "q", detail: "q needs at least one letter or digit.")) {
            try await mock.send(Routes.Sessions.search("---"))
        }
    }

    @Test("Workouts: eight weeks of logs, weeks start on Monday, a log is added, edited, deleted")
    func logs() async throws {
        let mock = fixedMock()
        let range = try await mock.send(Routes.Guides.logs(from: "2026-10-01", to: "2026-11-26"))
        #expect(range.logs.count >= 15)
        #expect(range.weeks.first?.start == "2026-09-28")
        #expect(range.weeks.map(\.sessions).reduce(0, +) == range.logs.count)
        #expect(range.latest?.day == "2026-11-24")
        await #expect(throws: APIError.badRequest(detail: "from and to are at most 62 days apart")) {
            try await mock.send(Routes.Guides.logs(from: "2026-08-01", to: "2026-11-26"))
        }

        let start = Fixtures.now.addingTimeInterval(-1800)
        let input = LogIn(
            source: .timer, session: "Séance A", startedAt: start, finishedAt: Fixtures.now, durationSeconds: 1800,
            completed: true, feeling: 4, notes: "",
            circuits: [
                LogCircuit(
                    name: "Circuit principal", roundsDone: 4, roundsPlanned: 4,
                    exercises: [LogExercise(name: "Squat goblet", reps: "12", load: "10 kg", done: true, efforts: [LogEffort(round: 4, rpe: 8)])])
            ],
            timeZone: TimeZone(identifier: "Europe/Paris"))
        let created = try await mock.send(Routes.Guides.addLog(guide: "programme-haut-du-corps", input))
        #expect(created.log.day == "2026-11-26" && created.log.time == "15:00")
        let history = try await mock.send(Routes.Guides.exerciseHistory(name: "Squat goblet", limit: 3))
        #expect(history.entries.first?.load == "10 kg")
        var edited = input
        edited.notes = "Bonne séance"
        #expect(try await mock.send(Routes.Guides.updateLog(created.log.id, edited)).log.notes == "Bonne séance")
        _ = try await mock.send(Routes.Guides.deleteLog(created.log.id))
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Guides.log(created.log.id)) }
    }

    @Test("Meals: a day with totals, a new meal is estimating, a correction is the user's")
    func meals() async throws {
        let mock = fixedMock()
        let day = try await mock.send(Routes.Meals.day("2026-11-26"))
        #expect(day.meals.count == 3)
        #expect(day.totals.proteinG == 64 && day.totals.estimated == 2)
        #expect(day.estimating.count == 1)
        #expect(day.days.first?.date == "2026-11-26")
        #expect(day.moments["aperitif"] == "Apéritif")
        #expect(try await mock.send(Routes.Meals.day("2026-11-23")).meals.contains { $0.estimate == nil })

        let photo = try Fixtures.mealPhoto("ff1ca948ad686740fc3d717d2f61f3a68f5b89bc9a765c058ed69bffd24a45d8.jpg")
        let created = try await mock.send(
            Routes.Meals.create(MealIn(date: "2026-11-26", time: "19:30", moment: .dinner, text: "Soupe", photo: .jpeg(photo))))
        #expect(created.meal.photo.hasSuffix(".jpg"))
        #expect(try await mock.send(Routes.Meals.day("2026-11-26")).estimating.contains(created.meal.id))
        #expect(try await mock.send(Routes.Images.mealPhoto(created.meal.photo)).count > 1000)

        let corrected = try await mock.send(Routes.Meals.correctEstimate(created.meal.id, EstimateCorrection(proteinG: 12, kcal: 300)))
        #expect(corrected.meal.estimate?.by == .user)
        await #expect(throws: APIError.invalid(field: "text", detail: "a photo or a text is needed")) {
            try await mock.send(Routes.Meals.create(MealIn(date: "2026-11-26", time: "19:30", moment: .dinner, text: "", photo: .keep)))
        }
    }

    @Test("Meals: each day has its advice, asked again on demand; a day without meals has none to give")
    func mealAdvice() async throws {
        let mock = fixedMock()
        let today = try await mock.send(Routes.Meals.day("2026-11-26"))
        let lunch = try #require(today.advice)
        // Made at lunch, before the snack still being estimated: outdated, and nothing starts yet.
        #expect(!lunch.fresh && !lunch.balanced && !today.advising)
        #expect(lunch.suggestions.contains { $0.recipe?.id == "poulet-riz-brocoli" })
        let balanced = try await mock.send(Routes.Meals.day("2026-11-24"))
        #expect(balanced.advice?.balanced == true && balanced.advice?.fresh == true && !balanced.advising)
        #expect(try await mock.send(Routes.Meals.day("2026-11-25")).advice?.balanced == false)

        let asked = try await mock.send(Routes.Meals.advise("2026-11-24"))
        #expect(asked.advising && asked.advice?.balanced == true)
        #expect(try await mock.send(Routes.Meals.day("2026-11-24")).advising)
        let noMeals = APIError.server(status: 409, code: "no_meals", detail: "No meal is noted on that day.")
        await #expect(throws: noMeals) { try await mock.send(Routes.Meals.advise("2026-11-10")) }
    }

    @Test("Meals: the advice is written once the day's estimates land, and a change outdates it")
    func mealAdviceLifecycle() throws {
        var db = MockDatabase(clock: MockClock(.fixed(Fixtures.now)), empty: false)
        let today = try #require(LocalDay(db.clock.today))
        #expect(db.advice[today]?.fresh == false && db.advising[today] == nil)
        for id in db.estimating.keys { db.estimating[id] = .distantPast }
        db.finishEstimates()
        #expect(db.advising[today] != nil)
        db.finishAdvice()
        #expect(db.advice[today]?.fresh == false)
        db.advising[today] = .distantPast
        db.finishAdvice()
        let fresh = try #require(db.advice[today])
        #expect(fresh.fresh && db.advising[today] == nil && !fresh.suggestions.isEmpty)

        db.mealsChanged(on: today)
        #expect(db.advice[today]?.fresh == false && db.advising[today] != nil)
        db.estimating[db.meals.first { $0.date == today }!.id] = Date()
        db.advising[today] = .distantPast
        db.finishAdvice()
        #expect(db.advice[today]?.fresh == false && db.advising[today] == nil)
        let started = db.adviseSoon(today)
        #expect(!started)
    }

    @Test("Knowledge: the space filter re-indexes, search marks, unknown ids are 404")
    func knowledge() async throws {
        let mock = fixedMock()
        let perso = try await mock.send(Routes.Knowledge.graph(space: .perso)).graph
        #expect(!perso.nodes.isEmpty && perso.nodes.allSatisfy { $0.space == .perso })
        #expect(perso.links.allSatisfy { $0.from < perso.nodes.count && $0.to < perso.nodes.count })
        let note = try await mock.send(Routes.Knowledge.note("protein-targets"))
        #expect(note.links.out.map(\.id) == ["lentil-curry"])
        #expect(note.links.in.map(\.id) == ["rest-days"])
        let search = try await mock.send(Routes.Knowledge.search("tuesday"))
        #expect(search.hits.first?.id == "acme-deploy-window")
        #expect(search.hits.first?.snippet.contains("«Tuesdays»") == true)
        #expect(try await mock.send(Routes.Knowledge.search("runbook")).hits.isEmpty)
        #expect(try await mock.send(Routes.Knowledge.search("runbook", includeExpired: true)).hits.count == 1)
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Knowledge.note("Nope/../x")) }
    }

    @Test("Devices: pairing, rename, push registration, unpairing")
    func devices() async throws {
        let flag = Flag()
        let mock = fixedMock(onUnauthorized: { await flag.raise() })
        let code = try await mock.send(Routes.Devices.pairingCode(kind: .app, name: "iPad"))
        #expect(code.pairURL.hasPrefix("hub://pair?host="))
        let paired = try await mock.send(Routes.Devices.pair(PairRequest(code: code.code, name: "iPad", platform: .ios)))
        #expect(paired.device.isMe && paired.token.hasPrefix("hub_"))
        #expect(try await mock.send(Routes.Devices.updateMe(DeviceUpdate(name: "iPad de Sam"))).device.name == "iPad de Sam")
        let push = PushRegistration(apnsToken: "ab", environment: .sandbox, categories: [:], hideWorkTitles: true, badge: .pro)
        #expect(try await mock.send(Routes.Devices.registerPush(push)).device.push.registered == true)
        _ = try await mock.send(Routes.Devices.delete(id: paired.device.id))
        await #expect(throws: APIError.unauthorized) { try await mock.send(Routes.overview()) }
        #expect(await flag.raised == 1)
    }

    @Test("Refresh: Work is skipped, the PC refreshes it")
    func refresh() async throws {
        let answer = try await fixedMock().send(Routes.refresh([.notes, .github, .ado]))
        #expect(answer.refreshing == [.notes, .github])
        #expect(answer.skipped == ["ado": .pcOnly])
    }

    @Test("Scenarios: empty, offline, failing, unpaired")
    func scenarios() async throws {
        let empty = fixedMock(.empty)
        #expect(try await empty.send(Routes.Reminders.list()).reminders.isEmpty)
        #expect(try await empty.send(Routes.Dev.activity()).prs.isEmpty)
        #expect(try await empty.send(Routes.overview()).attention.isEmpty)
        #expect(try await empty.send(Routes.Knowledge.graph()).graph.nodes.isEmpty)

        await #expect(throws: APIError.offline) { try await fixedMock(.offline).send(Routes.overview()) }
        let failing = fixedMock(.failing)
        await #expect(throws: APIError.upstream(detail: "mock failure")) { try await failing.send(Routes.Dev.activity()) }
        _ = try await failing.send(Routes.Reminders.done("2026-11-20-appeler-le-comptable"))
        await #expect(throws: APIError.unauthorized) { try await fixedMock(.unpaired).send(Routes.overview()) }
    }

    @Test("Controls: offline toggle, injected failures, recorded requests")
    func controls() async throws {
        let mock = fixedMock()
        await mock.setOffline(true)
        await #expect(throws: APIError.offline) { try await mock.send(Routes.Reminders.done("2026-11-20-appeler-le-comptable")) }
        await mock.setOffline(false)
        await mock.fail("POST /reminders/*/done", with: .changedElsewhere(current: nil))
        do {
            _ = try await mock.send(Routes.Reminders.done("2026-11-20-appeler-le-comptable"))
            Issue.record("expected a 412")
        } catch {
            #expect(error.code == "changed_elsewhere")
            #expect(error.currentItem(as: Reminder.self)?.id == "2026-11-20-appeler-le-comptable", "the 412 carries the item")
        }
        await mock.fail("GET /dev", with: .rateLimited(retryAfter: .seconds(30)))
        await #expect(throws: APIError.rateLimited(retryAfter: .seconds(30))) { try await mock.send(Routes.Dev.activity()) }
        await mock.clearFailures()
        _ = try await mock.send(Routes.Dev.activity())
        let recorded = await mock.recordedRequests()
        #expect(recorded.count == 4)
        #expect(recorded.last?.path == "/dev")
        #expect(recorded.allSatisfy { $0.headers["Authorization"]?.hasPrefix("Bearer hub_") == true })
    }

    @Test("Recorded requests keep the last ones only, without large bodies")
    func recordedCap() async throws {
        let mock = fixedMock()
        let photo = Data(count: MockServer.recordedBodyLimit)
        _ = try? await mock.send(
            Routes.Meals.create(MealIn(date: "2026-11-26", time: "19:30", moment: .dinner, text: "Soupe", photo: .jpeg(photo))))
        var recorded = await mock.recordedRequests()
        #expect(recorded.last?.body == nil)
        #expect((recorded.last?.bodySize ?? 0) > MockServer.recordedBodyLimit)
        for _ in 0..<(MockServer.recordedLimit + 5) { _ = try await mock.send(Routes.settings()) }
        recorded = await mock.recordedRequests()
        #expect(recorded.count == MockServer.recordedLimit)
        #expect(recorded.allSatisfy { $0.path == "/settings" })
    }

    @Test("Failures from the launch arguments answer the API code they name")
    func launchFailures() async throws {
        guard case .mock(var options) = HubMode.resolve(arguments: [
            "-HubMock", "1", "-HubMockFail",
            "PUT /reminders/*=changed_elsewhere, POST /meals=too_large, GET /dev=rate_limited, GET /overview=503, GET /tasks",
        ]).mode else {
            Issue.record("expected mock mode")
            return
        }
        options.clock = .fixed(Fixtures.now)
        options.latency = .zero
        let mock = MockHubClient(options: options)
        do {
            _ = try await mock.send(
                Routes.Reminders.update("2026-11-22-assurance-auto", ReminderForm(title: "t", on: "2026-11-30"), rev: nil))
            Issue.record("expected a 412")
        } catch {
            #expect(error.currentItem(as: Reminder.self)?.title == "Renouveler l'assurance auto")
        }
        await #expect(throws: APIError.tooLarge) {
            try await mock.send(Routes.Meals.create(MealIn(date: "2026-11-26", time: "19:30", moment: .dinner, text: "x", photo: .keep)))
        }
        await #expect(throws: APIError.rateLimited(retryAfter: .seconds(60))) { try await mock.send(Routes.Dev.activity()) }
        await #expect(throws: APIError.server(status: 503, code: nil, detail: nil)) { try await mock.send(Routes.overview()) }
        await #expect(throws: APIError.upstream(detail: "mock failure")) { try await mock.send(Routes.Tasks.list()) }
    }

    @Test("Launch arguments choose the mock and its scenario")
    func launchArguments() {
        #expect(HubMode.from(arguments: ["Lineup"]) == .live)
        #expect(HubMode.from(arguments: ["Lineup", "-HubMock", "0"]) == .live)
        guard case .mock(let options) = HubMode.from(arguments: [
            "Lineup", "-HubMock", "1", "-HubMockScenario", "offline", "-HubMockLatency", "800", "-HubMockClock", "fixed",
            "-HubMockFail", "GET /dev, POST /meals", "-HubRoute", "hub://pr/x",
        ]) else {
            Issue.record("expected mock mode")
            return
        }
        #expect(options.scenario == .offline)
        #expect(options.latency == .milliseconds(800))
        #expect(options.clock == .fixed(Fixtures.now))
        #expect(options.failures == [MockFailure("GET /dev"), MockFailure("POST /meals")])

        // A flag without a value before -HubMock does not swallow it.
        #expect(HubMode.from(arguments: ["Lineup", "-SomeFlag", "-HubMock", "1"]).isMock)
        #expect(HubMode.from(arguments: ["Lineup", "-HubMockScenario", "empty", "-HubMock", "1"]) == .mock({
            var expected = MockOptions.preview
            expected.scenario = .empty
            return expected
        }()))

        let mixedCase = HubMode.resolve(arguments: ["-HubMock", "YES", "-HubMockScenario", "Offline"])
        #expect(mixedCase.mode == .mock({
            var expected = MockOptions.preview
            expected.scenario = .offline
            return expected
        }()))
        #expect(mixedCase.warnings.isEmpty)

        let unknown = HubMode.resolve(arguments: ["-HubMock", "1", "-HubMockScenario", "ofline", "-HubMockClock", "frozen"])
        #expect(unknown.mode == .mock(.preview))
        #expect(unknown.warnings.count == 2)
        #expect(unknown.warnings.first?.contains("ofline") == true)
        let maybe = HubMode.resolve(arguments: ["-HubMock", "maybe"])
        #expect(maybe.mode == .live)
        #expect(maybe.warnings == ["-HubMock maybe: expected 1 or 0"])

        let bare = HubMode.resolve(arguments: ["Lineup", "-HubMock"])
        #expect(bare.mode == .live)
        #expect(bare.warnings == ["-HubMock: no value, ignored"])
        let noClock = HubMode.resolve(arguments: ["-HubMock", "1", "-HubMockClock", "-HubMockScenario", "empty"])
        guard case .mock(let partial) = noClock.mode else {
            Issue.record("expected mock mode")
            return
        }
        #expect(partial.scenario == .empty && partial.clock == .live)
        #expect(noClock.warnings == ["-HubMockClock: no value, ignored"])
        let lower = HubMode.resolve(arguments: ["-hubmock", "1"])
        #expect(lower.mode == .live)
        #expect(lower.warnings == ["-hubmock: ignored, the key is -HubMock"])
        let alone = HubMode.resolve(arguments: ["-HubMockScenario", "empty"])
        #expect(alone.mode == .live)
        #expect(alone.warnings == ["-HubMock* options ignored without -HubMock 1"])
        let badCode = HubMode.resolve(arguments: ["-HubMock", "1", "-HubMockFail", "GET /dev=teapot,GET /x=200"])
        #expect(badCode.mode == .mock(.preview))
        #expect(badCode.warnings.count == 2)
    }

    @Test("Ids stay unique when two reminders share a title on the same day")
    func reminderIDs() async throws {
        let mock = fixedMock()
        let first = try await mock.send(Routes.Reminders.create(ReminderForm(title: "Acheter du pain", on: "2026-11-27")))
        let second = try await mock.send(Routes.Reminders.create(ReminderForm(title: "Acheter du pain", on: "2026-11-28")))
        #expect(first.reminder.id == "2026-11-26-acheter-du-pain")
        #expect(second.reminder.id == "2026-11-26-acheter-du-pain-2")
        let pr = "widgets-412-117f2240"
        _ = try await mock.send(Routes.Dev.ack(pr: pr, AckRequest(remindOn: "2026-11-27")))
        _ = try await mock.send(Routes.Dev.ack(pr: pr, AckRequest(remindOn: "2026-11-28")))
        let ids = try await mock.send(Routes.Reminders.list()).reminders.map(\.id)
        #expect(Set(ids).count == ids.count)
    }

    @Test("Marking a repeating reminder done moves next by its rule")
    func repeatingNext() async throws {
        let mock = fixedMock()
        let daily = try await mock.send(
            Routes.Reminders.create(ReminderForm(title: "Vitamines", on: "2026-11-20 08:00", every: "day")))
        #expect(try await mock.send(Routes.Reminders.done(daily.reminder.id)).reminder.next == "2026-11-27 08:00")
        // Thursday 26: the next of "monday, thursday" is Monday 30.
        #expect(try await mock.send(Routes.Reminders.done("2026-11-03-arroser-les-plantes")).reminder.next == "2026-11-30 09:00")
        #expect(try await mock.send(Routes.Reminders.done("2026-11-02-point-equipe")).reminder.next == "2026-11-27 09:15")

        // Thursday 26 November, 15:30: the rules of `hub_notes.next_time`.
        let clock = MockClock(.fixed(Fixtures.now))
        func next(_ every: String, on: String = "2026-11-23", times: [String]? = ["09:00"], done: String? = nil,
                  until: String? = nil) -> String? {
            clock.nextTime(on: on, until: until, every: every, times: times, done: done)
        }
        #expect(next("3 days") == "2026-11-29 09:00")
        #expect(next("3 days", on: "2026-11-20") == "2026-11-29 09:00")
        #expect(next("weekday", done: "2026-11-26") == "2026-11-27 09:00")
        #expect(next("weekday", done: "2026-11-27") == "2026-11-30 09:00", "the done day is skipped, then the weekend")
        #expect(next("month", on: "2026-10-26") == "2026-12-26 09:00")
        #expect(next("month", on: "2026-01-31") == "2026-11-30 09:00", "the last day of a shorter month")
        #expect(next("friday, monday") == "2026-11-27 09:00")
        #expect(next("day", times: ["18:00", "08:00"]) == "2026-11-26 18:00")
        #expect(next("day", on: "2026-11-23 07:30", times: nil) == "2026-11-27 07:30", "on's time when there is no times")
        #expect(next("day", times: ["08:00"], until: "2026-11-26") == nil, "nothing left before until")
        #expect(next("0 days") == nil)
        #expect(next("day", on: "2026-12-01") == "2026-12-01 09:00", "a rule starts on its on")
    }

    @Test("Attention follows §7.1: an unread human comment counts, a valid ack is read on the mock's clock")
    func attentionRules() async throws {
        let mock = fixedMock()
        let clock = MockClock(.fixed(Fixtures.now))
        var pr = try #require(try await mock.send(Routes.Dev.activity()).prs.first { $0.id == "widgets-412-117f2240" })
        pr.waitingCode = .review
        MockServer.recompute(&pr, clock: clock)
        #expect(pr.attention, "unread comment from a human")
        for index in pr.changes.indices { pr.changes[index].bot = true }
        MockServer.recompute(&pr, clock: clock)
        #expect(!pr.attention, "only bots")

        let acked = try await mock.send(Routes.Dev.ack(pr: "widgets-412-117f2240", AckRequest(until: "2026-11-26")))
        #expect(acked.pr.attention == false, "an ack is valid through its until day on the mock's day")
        let later = MockClock(.fixed(Fixtures.now.addingTimeInterval(86_400)))
        var expired = acked.pr
        MockServer.recompute(&expired, clock: later)
        #expect(expired.attention)
    }

    @Test("Moved fixtures are settled on now: nothing local lies in the future, due states follow the hour")
    func settledClock() throws {
        let asWritten = MockDatabase(clock: MockClock(.fixed(Fixtures.now)), empty: false)
        var settled = asWritten
        settled.settleOnNow()
        #expect(settled.reminders == asWritten.reminders)
        #expect(settled.tasks == asWritten.tasks)
        #expect(settled.handoffs == asWritten.handoffs)
        #expect(settled.meals == asWritten.meals)
        // At the anchor the schedules read against now are the fixtures' own states and next times.
        let reminders = try HubJSON.decoder().decode(RemindersResponse.self, from: Fixtures.data("reminders")).reminders
        #expect(asWritten.reminders.map { [$0.id, $0.state.rawValue] } == reminders.map { [$0.id, $0.state.rawValue] })
        let tasks = try HubJSON.decoder().decode(TasksResponse.self, from: Fixtures.data("tasks")).tasks
        #expect(asWritten.tasks.map { [$0.id, $0.state.rawValue] } == tasks.map { [$0.id, $0.state.rawValue] })

        let paris = MockClock(.fixed(Fixtures.now)).calendar
        let morning = try #require(paris.date(from: DateComponents(year: 2026, month: 12, day: 3, hour: 8, minute: 5)))
        let early = MockDatabase(clock: MockClock(.fixed(morning)), empty: false)
        #expect(early.clock.today == "2026-12-03")
        #expect(early.handoffs.allSatisfy { early.clock.date(local: $0.date ?? "")! <= morning })
        #expect(early.handoffs.compactMap(\.started).allSatisfy { early.clock.date(local: $0)! <= morning })
        #expect(early.meals.filter { $0.date.description == "2026-12-03" }.map(\.time) == ["07:40"])
        #expect(early.meals.allSatisfy { ($0.createdAt ?? .distantPast) <= morning })
        #expect(early.reminders.first { $0.id == "2026-11-24-sortir-les-poubelles" }?.state == .later)

        let night = try #require(paris.date(from: DateComponents(year: 2026, month: 12, day: 3, hour: 23, minute: 17)))
        let late = MockDatabase(clock: MockClock(.fixed(night)), empty: false)
        #expect(late.reminders.first { $0.id == "2026-11-24-sortir-les-poubelles" }?.state == .due)
        #expect(late.meals.filter { $0.date.description == "2026-12-03" }.count == 3)
    }

    @Test("With the live clock an unchanged overview still answers 304")
    func liveOverviewETag() async throws {
        let mock = MockHubClient(options: MockOptions(clock: .live))
        guard case .modified(_, let etag?, _) = try await mock.fetch(Routes.overview(), ifNoneMatch: nil) else {
            Issue.record("expected a body with an ETag")
            return
        }
        try await Task.sleep(for: .milliseconds(1100))
        #expect(try await mock.fetch(Routes.overview(), ifNoneMatch: etag) == .notModified)
    }

    @Test("With the live clock the fixtures move to today")
    func liveClock() async throws {
        let mock = MockHubClient(options: MockOptions(clock: .live))
        let clock = MockClock(.live)
        let overview = try await mock.send(Routes.overview())
        #expect(abs(overview.generatedAt.timeIntervalSinceNow) < 65, "to the minute, as the hub")
        #expect(overview.today.meals?.date.description == clock.today)
        let reminders = try await mock.send(Routes.Reminders.list())
        #expect(reminders.reminders.contains { $0.on == "\(clock.today) 09:00" })
        let dev = try await mock.send(Routes.Dev.activity())
        let github = try #require(dev.sources.github?.refreshedAt)
        #expect(abs(Date().timeIntervalSince(github) - 110) < 10)
    }

    @Test("Route patterns match one segment per star")
    func patterns() {
        #expect(MockServer.matches("POST /reminders/abc/done", pattern: "POST /reminders/*/done"))
        #expect(!MockServer.matches("POST /reminders/abc/snooze", pattern: "POST /reminders/*/done"))
        #expect(MockServer.matches("GET /dev", pattern: "get /dev"))
        #expect(MockServer.matches("DELETE /meals/x", pattern: "* *"))
        #expect(!MockServer.matches("GET /dev/builds/x", pattern: "GET /dev"))
    }
}
