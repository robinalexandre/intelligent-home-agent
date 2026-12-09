import HubAPI
import HubCore
import HubDesign
import SwiftUI
import XCTest

@testable import Lineup

/// Sending emails on the Mac: the email waiting on its own card in the chat, the same card
/// during its seconds to cancel, and Envoi des mails under the assistant.
@MainActor
final class MailSendSnapshots: XCTestCase {
    override func setUp() async throws {
        if case .fixed(let now) = MockOptions.fixed.clock { HubClock.pin(at: now) }
    }

    override func tearDown() async throws {
        HubClock.reset()
    }

    private func loaded() -> AppModel {
        let model = AppModel.preview(.fixed)
        wait { await model.chat.load() }
        return model
    }

    private func card(_ model: AppModel) throws -> ChatMessage {
        try XCTUnwrap(model.chat.messages.last { $0.kind == .proposals && $0.items.contains(where: \.sendsEmail) })
    }

    private func phone(_ model: AppModel) -> some View {
        NavigationStack { ChatRootView(route: .thread) }
            .environment(\.shellColumn, .single)
            .lineupEnvironment(model)
    }

    func testTheEmailCardInTheChat() throws {
        let model = loaded()
        model.router.reveal(.chat(.thread))
        try snapshotShell(model, named: "mac-send-card")
    }

    func testTheEmailCardAtPhoneWidth() throws {
        try snapshotView(phone(loaded()), named: "send-card-phone", size: CGSize(width: 393, height: 1100))
    }

    func testTheCountdownAfterTheTap() throws {
        let model = loaded()
        let card = try card(model)
        let email = try XCTUnwrap(card.items.first(where: \.sendsEmail))
        wait {
            _ = await model.chat.approve([email], on: card)
            await model.chat.load()
        }
        let held = try XCTUnwrap(try self.card(model).items.first(where: \.sendsEmail))
        XCTAssertTrue(held.isHeld(at: Date()))
        try snapshotView(phone(model), named: "send-undo-phone", size: CGSize(width: 393, height: 1100))
    }

    func testEmailsStayOutOfASelection() throws {
        let model = loaded()
        let card = try card(model)
        XCTAssertTrue(card.items.allSatisfy(\.sendsEmail))
        let first = try XCTUnwrap(model.chat.messages.first { $0.kind == .proposals })
        XCTAssertFalse(first.items.contains(where: \.sendsEmail))
    }

    func testSendingEmailsInTheShell() throws {
        try snapshotScreen(.settings(.mailSend), named: "mail-send")
    }

    func testTheRouteIsAnAssistantScreenGatedByItsFeature() {
        XCTAssertEqual(Route.settings(.mailSend).features, [.mailSend])
        XCTAssertEqual(Place.parent(of: .settings(.mailSend)), .assistant)
        let capabilities = HubCapabilities(defaults: nil)
        capabilities.update(HubAbout(features: ["chat", "autonomy"]))
        XCTAssertFalse(AssistantScreen.offered(by: capabilities).contains(.mailSend))
        capabilities.update(HubAbout(features: ["chat", "autonomy", "mail_send"]))
        XCTAssertTrue(AssistantScreen.offered(by: capabilities).contains(.mailSend))
    }

    private func wait(_ work: @escaping @MainActor () async -> Void) {
        let done = expectation(description: "loaded")
        Task {
            await work()
            done.fulfill()
        }
        wait(for: [done], timeout: 20)
    }
}
