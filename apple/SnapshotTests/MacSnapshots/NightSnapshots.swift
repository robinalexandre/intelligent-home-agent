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

    /// Portrait's long lists in full, behind "Tout voir".
    func testPortraitLists() throws {
        try snapshotScreen(.settings(.portraitFacts), named: "night-portrait-facts")
        try snapshotScreen(.settings(.portraitGuesses), named: "night-portrait-guesses")
    }

    func testEmptyHub() throws {
        let options = MockOptions(scenario: .empty, clock: .fixed(MockOptions.fixedNow))
        try snapshotScreen(.settings(.portrait), named: "night-portrait-empty", model: .preview(options))
        try snapshotScreen(.settings(.dreams), named: "night-dreams-empty", model: .preview(options))
    }

    /// Opened from the assistant's card, each screen is the one the detail column shows, above
    /// the card, itself above the chat.
    func testEachScreenOpenedFromTheChat() throws {
        for screen in AssistantScreen.allCases {
            let model = AppModel.preview()
            model.router.reveal(.chat(.thread))
            AssistantCard.open(.settings(.assistantCard), in: model.router.detailColumnContext, router: model.router)
            AssistantCard.open(.settings(screen.route), in: model.router.detailColumnContext, router: model.router)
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

    /// The chat's title opens the assistant's card on the Mac too, above the chat; each screen
    /// opens above the card, one Back leading to the card, then one to the chat.
    func testTheCardOpensEachScreenAboveTheChat() {
        for screen in AssistantScreen.allCases {
            let mac = Router(layout: .columns)
            mac.reveal(.chat(.thread))
            XCTAssertEqual(mac.sidebar, .chat)
            XCTAssertEqual(mac.detail, .chat(.thread))
            AssistantCard.open(.settings(.assistantCard), in: mac.detailColumnContext, router: mac)
            AssistantCard.open(.settings(screen.route), in: mac.detailColumnContext, router: mac)
            XCTAssertEqual(mac.detail, .chat(.thread), "\(screen): the chat stays under it")
            XCTAssertEqual(mac.detailPath, [.settings(.assistantCard), .settings(screen.route)], "\(screen): on the card, one Back")
            mac.detailPath.removeLast()
            XCTAssertEqual(mac.detailPath, [.settings(.assistantCard)], "\(screen): Back leads to the card")
            mac.detailPath.removeLast()
            XCTAssertEqual(mac.detail, .chat(.thread), "\(screen): then to the chat")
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

        capabilities.update(HubAbout(features: ["portrait", "dreams", "followups", "sentinel", "autonomy", "mail_send"]))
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

    /// A dream or an idea only steers the next nights: "Utile", never "Garder"; a fact is what
    /// the memory keeps: "Retenir". Answering is optional, said once at the top.
    func testEachAnswerSaysWhatItDoes() {
        XCTAssertEqual(NightCopy.string("night.dreams.useful"), "Utile")
        XCTAssertEqual(NightCopy.string("night.dreams.not_useful"), "Pas utile")
        XCTAssertEqual(NightCopy.answered(.kept, feminine: false), "Noté utile")
        XCTAssertEqual(NightCopy.answered(.dropped, feminine: true), "Notée pas utile")
        XCTAssertEqual(NightCopy.string("night.dreams.useful.note"), "Sert seulement à orienter ses prochaines nuits.")
        XCTAssertEqual(NightCopy.string("night.keep.keep"), "Retenir")
        XCTAssertEqual(NightCopy.string("night.keep.drop"), "Pas besoin")
        XCTAssertEqual(NightCopy.string("night.keep.note \("Sam")"), "Sam s’en souviendra à chaque demande.")
        XCTAssertTrue(NightCopy.string("night.dreams.intro \("Sam")").hasSuffix("Tu peux ne rien répondre."))
        XCTAssertEqual(NightCopy.string("night.keep.link \(2)"), "2 choses apprises la nuit, à retenir si tu veux")
    }

    /// Portrait shows the five facts written last; the rest wait behind "Tout voir", which opens
    /// under the assistant like Portrait itself.
    func testTheNewestFactsComeFirst() {
        func fact(_ id: String, _ day: Int?) -> MemoryFact {
            MemoryFact(id: id, text: id, since: day.map { LocalDay(year: 2026, month: 11, day: $0) }, until: nil)
        }
        let facts = [fact("a", 2), fact("b", nil), fact("c", 20), fact("d", 2), fact("e", nil)]
        XCTAssertEqual(PortraitScreen.recentFirst(facts).map(\.id), ["c", "d", "a", "e", "b"])
        XCTAssertEqual(Route.settings(.portraitFacts).features, [.portrait])
        XCTAssertEqual(Route.settings(.portraitGuesses).features, [.portrait])
        let phone = Router(layout: .tabs)
        phone.reveal(.settings(.portraitFacts))
        XCTAssertEqual(phone.tab, .assistant)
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
