import HubAPI
import HubCore
import HubDesign
import HubFixtures
import SwiftUI
import XCTest

@testable import Lineup

/// Réglages › Comptes on Mac, on the mock's fixtures: the list, one account's services and
/// calendars, and the steps of Ajouter un compte.
@MainActor
final class AccountsSnapshots: XCTestCase {
    override func setUp() async throws {
        if case .fixed(let now) = MockOptions.fixed.clock { HubClock.pin(at: now) }
    }

    override func tearDown() async throws {
        HubClock.reset()
    }

    func testTheList() throws {
        let view = NavigationStack { SettingsSectionView(section: .accounts) }
            .lineupEnvironment(.preview())
        try snapshotView(view, named: "accounts-list", size: CGSize(width: 620, height: 760))
    }

    func testAnAccountsCalendars() async throws {
        let model = AppModel.preview()
        let accounts = AccountsModel(client: model.repository.client)
        await accounts.load()
        let view = NavigationStack { AccountDetailView(accounts: accounts, id: "acc_3f9a1c2b") }
            .lineupEnvironment(model)
        try snapshotView(view, named: "accounts-detail", size: CGSize(width: 620, height: 1100))
    }

    func testTheAddSheet() async throws {
        let model = AppModel.preview()
        let accounts = AccountsModel(client: model.repository.client)
        await accounts.load()
        let picker = AddAccountSheet(accounts: accounts, start: AddAccountStart()) { _ in }
            .lineupEnvironment(model)
        try snapshotView(picker, named: "accounts-add", size: CGSize(width: 560, height: 680))
    }

    func testTheSectionIsGatedByTheHub() {
        XCTAssertEqual(SettingsRoute.Section.accounts.feature, .accounts)
        XCTAssertEqual(Route.settings(.section(.accounts)).features, [.accounts])
        let capabilities = HubCapabilities(defaults: nil)
        capabilities.update(HubAbout(features: ["guides"]))
        XCTAssertFalse(SettingsRoute.Section.groups(offered: capabilities).joined().contains(.accounts))
        capabilities.update(HubAbout(features: ["guides", "accounts"]))
        XCTAssertTrue(SettingsRoute.Section.groups(offered: capabilities).joined().contains(.accounts))
    }

    func testThePasswordFormSendsWhatItAsksOnly() throws {
        let page = try Fixtures.decode(AccountsPage.self, from: "accounts")
        let icloud = try XCTUnwrap(page.providers.first { $0.id == .icloud })
        let other = try XCTUnwrap(page.providers.first { $0.id == .other })
        var fields = PasswordFields(address: " jo@example.com ", password: "abcd", imapHost: "mail.example.com", imapPort: "993")
        XCTAssertTrue(fields.isComplete(for: icloud))
        let sent = fields.request(provider: icloud, services: AccountChoices(mail: .init(on: true)))
        XCTAssertEqual(sent.address, "jo@example.com")
        XCTAssertNil(sent.imap, "iCloud's servers are the hub's preset")
        let typed = fields.request(provider: other, services: AccountChoices(mail: .init(on: true)))
        XCTAssertEqual(typed.imap, AccountHost(host: "mail.example.com", port: 993))
        fields.imapHost = ""
        XCTAssertFalse(fields.isComplete(for: other))
        fields.password = ""
        XCTAssertFalse(fields.isComplete(for: icloud))
    }
}
