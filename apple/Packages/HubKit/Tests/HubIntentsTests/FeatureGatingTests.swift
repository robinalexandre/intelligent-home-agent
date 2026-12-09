import Foundation
import HubAPI
import HubCore
import HubFixtures
import Testing

@testable import HubIntents

@Suite("A feature turned off on the hub is hidden everywhere (hub-api.md §2.5)")
struct FeatureGatingTests {
    @Test("GET /features decodes, with what waits for a restart")
    func decodesTheList() throws {
        let body = Data(
            #"""
            {"features": [
              {"name": "meals", "label": "Repas", "setting": "MEALS_ENABLED", "on": false, "default": true,
               "served": false, "switchable": true, "missing": null, "restart_needed": true},
              {"name": "kb", "label": "Base de connaissances", "setting": "KB_URL", "on": false, "default": true,
               "served": false, "switchable": false, "missing": "Il faut KB_URL et KB_TOKEN.", "restart_needed": false},
              {"name": "car", "label": "Voiture", "setting": "CAR_PROVIDER", "on": true, "default": false,
               "served": true, "switchable": true, "missing": null, "restart_needed": true}
            ]}
            """#.utf8)
        let list = try HubJSON.decoder().decode(FeatureList.self, from: body)
        #expect(list.features.map(\.name) == ["meals", "kb", "car"])
        #expect(list.features[0].feature == .meals && list.features[0].isDefaultOn)
        #expect(list.features[0].pendingRestart == .stillUsedUntilRestart)
        #expect(list.features[1].feature == .knowledge && list.features[1].missing == "Il faut KB_URL et KB_TOKEN.")
        #expect(list.features[1].pendingRestart == nil)
        // A feature the app does not know yet still lists, with its label.
        #expect(list.features[2].feature == nil && list.features[2].pendingRestart == .assistantAfterRestart)
    }

    @Test("A switch is a PUT of {on} on the feature's name, in French")
    func switchRoute() throws {
        let endpoint = Routes.Features.turn("meals", on: false)
        #expect(endpoint.method == .put)
        #expect(endpoint.path == "/features/meals")
        #expect(endpoint.query.contains(QueryItem("lang", "fr")))
        #expect(Routes.Features.list().path == "/features")
    }

    @Test("Demo mode lists every screen on, and its /about lists none: everything shows")
    func demoShowsEverything() async throws {
        let mock = MockHubClient(options: .fixed)
        #expect(try await mock.send(Routes.Hub.about()).features == nil)
        let list = try await mock.send(Routes.Features.list())
        let screens = list.features.filter { $0.feature != nil }
        #expect(!screens.isEmpty && screens.allSatisfy { $0.on && $0.switchable && $0.kind == .on })
        #expect(list.features.first { $0.name == "push" }?.kind == .onEachDevice)
        #expect(try await mock.send(Routes.Features.toConnect()).count == 3)
        #expect(try await mock.send(Routes.Features.turn("meals", on: false)).feature.on == false)
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Features.turn("nope", on: true)) }
    }

    @Test("A hero card names the feature it leads to")
    func heroFeatures() {
        #expect(PersoHeroChoice.meal(.lunch).feature == .meals)
    }

    @Test("Aujourd'hui keeps only the rows of the features that are on")
    func todayFollowsTheFeatures() throws {
        let overview = try Fixtures.overview
        #expect(overview.attention.contains { $0.kind == .reminder })
        let offers: (HubFeature) -> Bool = { $0 != .reminders && $0 != .meals && $0 != .sessions }
        let kept = overview.offered(offers)
        for items in [kept.attention, kept.running, kept.news, kept.sinceYesterday, kept.ready] {
            #expect(!items.contains { $0.kind == .reminder })
        }
        #expect(kept.today.remindersLater.isEmpty && kept.today.meals == nil && kept.recentSessions.isEmpty)
        let removed = overview.attention.filter { $0.kind == .reminder }.count
        #expect(kept.counts.attention == overview.counts.attention - removed)
        #expect(overview.offered { _ in true } == overview)
    }

    @Test("A hub with the food journal off (opt-in) sends no meals: no row, no meal card")
    func foodJournalOff() throws {
        var json = try #require(JSONSerialization.jsonObject(with: Fixtures.data("overview")) as? [String: Any])
        var today = try #require(json["today"] as? [String: Any])
        today["meals"] = NSNull()
        json["today"] = today
        let overview = try HubJSON.decoder().decode(
            Overview.self, from: JSONSerialization.data(withJSONObject: json))
        #expect(overview.today.meals == nil && overview.offered { _ in true }.today.meals == nil)
        let lunch = LocalTime(hour: 12, minute: 40)
        let next = PersoHeroChoice.NextSession(guideID: "g", guideTitle: "Programme", session: 0, sessionName: "A")
        // The app reads no journal while it is off: the hero goes on to the next card.
        #expect(PersoHeroChoice.choose(.init(localTime: lunch, mealsLogged: nil, nextSession: next, now: .now)) == .nextSession(next))
        #expect(PersoHeroChoice.choose(.init(localTime: lunch, mealsLogged: [], nextSession: next, now: .now)) == .meal(.lunch))
    }

    @Test("A deep link names the feature of the screen it opens")
    func linkKinds() {
        #expect(HubFeature(linkKind: "meals") == .meals)
        #expect(HubFeature(linkKind: "workout") == .guides)
        #expect(HubFeature(linkKind: "log") == .guides)
        #expect(HubFeature(linkKind: "note") == .knowledge)
        #expect(HubFeature(linkKind: "run") == .dev)
        #expect(HubFeature(linkKind: "today") == nil)
        #expect(HubFeature(linkKind: "timers") == nil)
    }

    @Test("A notification of a feature turned off keeps no button")
    func notificationButtons() {
        let noMeals: (HubFeature) -> Bool = { $0 != .reminders }
        #expect(NotificationCategory.reminderDue.actions(offering: noMeals).isEmpty)
        #expect(NotificationCategory.reminderDue.actions(offering: { _ in true }) == NotificationCategory.reminderDue.actions)
        #expect(NotificationCategory.timerDone.actions(offering: { _ in false }) == NotificationCategory.timerDone.actions)
        for category in NotificationCategory.allCases where category != .timerDone {
            #expect(category.feature != nil, "\(category.rawValue)")
        }
    }

    @Test("A push naming features asks for /about again")
    func silentRefresh() {
        #expect(RefreshedList(rawValue: "features") == .features)
    }

    @Test("Demo mode shows every feature; widgets and intents follow what the app read")
    func runtimeFollowsTheApp() async throws {
        let saved = FeatureAvailability.missing
        defer { FeatureAvailability.missing = saved }
        #expect(IntentRuntime.demo().offers(.meals))
        FeatureAvailability.missing = [.meals]
        #expect(IntentRuntime.demo().offers(.meals))
        let runtime = IntentRuntime(
            repository: IntentRuntime.demo().repository, connection: .paired,
            pendingWrites: IntentRuntime.demo().pendingWrites)
        guard FeatureAvailability.missing == [.meals] else { return }  // No App Group in this process.
        #expect(!runtime.offers(.meals) && runtime.offers(.guides))
        #expect(throws: IntentFailure.self) { try runtime.require(.meals) }
        #expect(await WidgetLoader(runtime: runtime).meals().availability == .turnedOff)
    }
}
