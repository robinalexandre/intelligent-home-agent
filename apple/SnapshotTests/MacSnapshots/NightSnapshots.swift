import HubAPI
import HubCore
import SwiftUI
import XCTest

@testable import Lineup

/// Portrait and Rêves (docs/hub-api.md §21, §22) on the demo's sample data: in the split view
/// under the assistant's sidebar item, light and dark, and the empty hub.
@MainActor
final class NightSnapshots: XCTestCase {
    func testPortrait() throws {
        try snapshotScreen(.settings(.portrait), named: "night-portrait")
    }

    func testDreams() throws {
        try snapshotScreen(.settings(.dreams), named: "night-dreams")
    }

    func testEmptyHub() throws {
        let options = MockOptions(scenario: .empty, clock: .fixed(MockOptions.fixedNow))
        try snapshotScreen(.settings(.portrait), named: "night-portrait-empty", model: .preview(options))
        try snapshotScreen(.settings(.dreams), named: "night-dreams-empty", model: .preview(options))
    }

    /// Opened from the chat's menu, each screen is the one the detail column shows, above the chat.
    func testEachScreenOpenedFromTheChat() throws {
        for screen in AssistantScreen.allCases {
            let model = AppModel.preview()
            model.router.reveal(.chat(.thread))
            AssistantMenu.open(.settings(screen.route), in: model.router.detailColumnContext, router: model.router)
            try snapshotShell(model, named: "night-from-chat-\(screen)")
        }
    }
}

/// Where the two screens live: the assistant's tab and sidebar item, Réglages › Assistant, and
/// their links; each listed only while the hub serves its feature.
@MainActor
final class NightNavigationTests: XCTestCase {
    func testLinksOpenUnderTheAssistant() {
        XCTAssertEqual(DeepLink.url(for: .settings(.portrait))?.absoluteString, "hub://portrait")
        XCTAssertEqual(DeepLink.url(for: .settings(.dreams))?.absoluteString, "hub://dreams")
        XCTAssertNil(DeepLink("hub://portrait/x"))

        let phone = Router(layout: .tabs)
        phone.reveal(.settings(.dreams))
        XCTAssertEqual(phone.tab, .assistant)
        XCTAssertEqual(phone.stacks[.assistant], [.settings(.dreams)])

        let mac = Router(layout: .columns)
        mac.reveal(.settings(.portrait))
        XCTAssertEqual(mac.sidebar, .assistant)
        XCTAssertEqual(mac.contentRoute, .settings(.assistantHome))
        XCTAssertEqual(mac.detail, .settings(.portrait))

        let options = LaunchOptions.from(arguments: ["-HubRoute", "hub://portrait"])
        XCTAssertEqual(options.link, .route(.settings(.portrait)))
    }

    /// The chat's menu lists every screen of the assistant on the Mac too: each one is pushed on
    /// the detail column above the chat, one Back leading to the chat again.
    func testTheChatMenuOpensEachScreenAboveTheChat() {
        for screen in AssistantScreen.allCases {
            let mac = Router(layout: .columns)
            mac.reveal(.chat(.thread))
            XCTAssertEqual(mac.sidebar, .chat)
            XCTAssertEqual(mac.detail, .chat(.thread))
            AssistantMenu.open(.settings(screen.route), in: mac.detailColumnContext, router: mac)
            XCTAssertEqual(mac.detail, .chat(.thread), "\(screen): the chat stays under it")
            XCTAssertEqual(mac.detailPath, [.settings(screen.route)], "\(screen): on top, one Back")
            mac.detailPath.removeLast()
            XCTAssertEqual(mac.detail, .chat(.thread), "\(screen): Back leads to the chat")
            XCTAssertEqual(mac.detailPath, [])
        }
    }

    /// Under the assistant's sidebar item, each screen is the detail of its list, and Portrait's
    /// row to Rêves goes one step deeper with Back to Portrait.
    func testEachScreenOpensFromTheAssistantsSidebarItem() {
        let mac = Router(layout: .columns)
        mac.sidebar = .assistant
        for screen in AssistantScreen.allCases {
            mac.listColumnContext.select(Route.settings(screen.route))
            XCTAssertEqual(mac.detail, .settings(screen.route))
            XCTAssertEqual(mac.detailPath, [])
        }
        mac.listColumnContext.select(Route.settings(.portrait))
        mac.detailColumnContext.select(Route.settings(.dreams))
        XCTAssertEqual(mac.detail, .settings(.portrait))
        XCTAssertEqual(mac.detailPath, [.settings(.dreams)])
    }

    func testEachScreenNeedsItsFeature() {
        XCTAssertEqual(Route.settings(.portrait).features, [.portrait])
        XCTAssertEqual(Route.settings(.dreams).features, [.dreams])

        let capabilities = HubCapabilities(defaults: nil)
        capabilities.update(HubAbout(features: ["followups", "dreams"]))
        XCTAssertEqual(AssistantScreen.offered(by: capabilities), [.dreams, .followUps])
        XCTAssertTrue(capabilities.offers(Place.assistant))

        capabilities.update(HubAbout(features: ["portrait", "dreams", "followups", "sentinel", "autonomy"]))
        XCTAssertEqual(AssistantScreen.offered(by: capabilities), AssistantScreen.allCases)

        capabilities.update(HubAbout(features: ["reminders"]))
        XCTAssertFalse(capabilities.offers(Place.assistant), "nothing of the assistant served: no tab")
    }

    /// No percentages, ids or raw states: dates and how likely a habit is, in words.
    func testWordsInsteadOfNumbers() {
        let today = LocalDay(year: 2026, month: 11, day: 26)
        XCTAssertEqual(NightCopy.likelihood(0.8), "Très probable")
        XCTAssertEqual(NightCopy.likelihood(0.55), "Probable")
        XCTAssertEqual(NightCopy.likelihood(0.2), "Possible")
        XCTAssertEqual(NightCopy.written(LocalDay(year: 2026, month: 11, day: 25), today: today), "Écrit cette nuit, d’après tes derniers échanges.")
        XCTAssertEqual(NightCopy.written(LocalDay(year: 2026, month: 11, day: 20), today: today), "Écrit le 21 novembre, d’après tes derniers échanges.")
        let fact = MemoryFact(id: "f", text: "t", since: LocalDay(year: 2026, month: 11, day: 25), until: LocalDay(year: 2026, month: 12, day: 20))
        XCTAssertEqual(NightCopy.factDates(fact, today: today), "Retenu hier · jusqu’au 20 décembre")
    }

    /// The assistant's name after « que » elides as French does.
    func testTheAssistantsNameElides() {
        XCTAssertTrue(NightCopy.string("night.portrait.intro \(French.before(.que, "Alma"))").hasPrefix("Ce qu’Alma sait de toi"))
        XCTAssertTrue(NightCopy.string("night.portrait.intro \(French.before(.que, "Sam"))").hasPrefix("Ce que Sam sait de toi"))
        XCTAssertTrue(AssistantScreen.portrait.footer("Élise").hasPrefix("Ce qu’Élise sait de toi"))
        XCTAssertTrue(AssistantScreen.portrait.footer("Hugo").hasPrefix("Ce qu’Hugo sait de toi"))
    }

    func testAReminderFromADreamStartsFromItsWords() {
        let long = String(repeating: "a", count: 250)
        let model = ReminderFormModel(
            reminder: nil, space: .perso, today: LocalDay(year: 2026, month: 11, day: 26), prefill: (long, "Le rêve"))
        XCTAssertEqual(model.draft.title.count, 200)
        XCTAssertEqual(model.draft.details, "Le rêve")
        XCTAssertFalse(model.isDirty, "nothing to discard before the user types")
    }
}
