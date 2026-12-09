import HubAPI
import HubCore
import HubDesign
import Observation
import SwiftUI

/// What the Accounts screen holds: the hub's providers and accounts (docs/hub-api.md §28), read
/// once it opens and changed by each tap. A password or a code goes to the hub and is forgotten
/// here; the hub never sends a secret back.
@Observable @MainActor
final class AccountsModel {
    private(set) var page: AccountsPage?
    var error: APIError?
    private(set) var loaded = false
    private(set) var working: Set<String> = []
    @ObservationIgnored let client: any HubClientProtocol

    init(client: any HubClientProtocol) {
        self.client = client
    }

    var accounts: [Account] { page?.accounts ?? [] }
    var providers: [AccountProvider] { (page?.providers ?? []).filter(\.canSignIn) }

    func account(_ id: String) -> Account? { accounts.first { $0.id == id } }

    func provider(_ id: AccountProviderID) -> AccountProvider? { page?.providers.first { $0.id == id } }

    func load() async {
        do throws(APIError) {
            page = try await client.send(Routes.Accounts.list())
            error = nil
        } catch {
            self.error = error
        }
        loaded = true
    }

    /// An account the sign-in just added.
    func added(_ account: Account) {
        guard page?.accounts.contains(where: { $0.id == account.id }) == false else { return replace(account) }
        withAnimation { page?.accounts.append(account) }
    }

    private func replace(_ account: Account) {
        guard let index = page?.accounts.firstIndex(where: { $0.id == account.id }) else { return }
        page?.accounts[index] = account
    }

    /// Shown at once, sent, then what the hub kept; a refusal puts it back and is returned.
    @discardableResult
    func update(_ account: Account, _ changes: AccountChanges, showing local: Account? = nil) async -> APIError? {
        if let local { replace(local) }
        working.insert(account.id)
        defer { working.remove(account.id) }
        do throws(APIError) {
            let saved = try await client.send(Routes.Accounts.update(account.id, changes)).account
            replace(saved)
            // A new default for events clears the others', in other accounts too.
            if changes.services?.calendar?.calendars?.contains(where: { $0.isDefault == true }) == true { await load() }
            return nil
        } catch {
            replace(account)
            return error
        }
    }

    func refreshCalendars(_ account: Account) async -> APIError? {
        working.insert(account.id)
        defer { working.remove(account.id) }
        do throws(APIError) {
            replace(try await client.send(Routes.Accounts.refreshCalendars(account.id)).account)
            return nil
        } catch {
            return error
        }
    }

    func remove(_ account: Account) async -> APIError? {
        working.insert(account.id)
        defer { working.remove(account.id) }
        do throws(APIError) {
            _ = try await client.send(Routes.Accounts.remove(account.id))
        } catch {
            return error
        }
        withAnimation { page?.accounts.removeAll { $0.id == account.id } }
        return nil
    }
}

/// Réglages › Comptes: every account the assistant reads, what it uses of each, and Ajouter un
/// compte. A row opens the account: its services, its calendars, pause and remove.
struct AccountsSettings: View {
    @Environment(AppModel.self) private var model
    @State private var accounts: AccountsModel?
    @State private var adding: AddAccountStart?
    @State private var opened: OpenedAccount?

    var body: some View {
        Form {
            if let accounts {
                content(accounts)
            } else {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
        }
        .task {
            let accounts = accounts ?? AccountsModel(client: model.repository.client)
            self.accounts = accounts
            await accounts.load()
            if let demo = AccountsDemo.start(model: model, accounts: accounts) {
                switch demo {
                case .add(let start): adding = start
                case .open(let id): opened = OpenedAccount(id: id, showsCalendars: true)
                }
            }
        }
        .refreshable { await accounts?.load() }
        .sheet(item: $adding) { start in
            if let accounts {
                AddAccountSheet(accounts: accounts, start: start) { account in
                    adding = nil
                    model.toasts.show(
                        ToastItem(
                            AccountsCopy.string("accounts.added \(account.label)"), symbol: "checkmark.circle",
                            symbolColor: .hub.statusOk))
                }
            }
        }
        .navigationDestination(item: $opened) { opened in
            if let accounts { AccountDetailView(accounts: accounts, id: opened.id, showsCalendars: opened.showsCalendars) }
        }
    }

    @ViewBuilder
    private func content(_ accounts: AccountsModel) -> some View {
        Section {
            Text(AccountsCopy.string("accounts.intro"))
                .font(.hub.footnote)
                .foregroundStyle(.secondary)
                .listRowBackground(Color.clear)
        }
        if let error = accounts.error {
            Section {
                AccountsErrorRow(error: error) { Task { await accounts.load() } }
            }
        } else if !accounts.loaded {
            Section { ProgressView().frame(maxWidth: .infinity) }
        }
        if accounts.page != nil {
            Section {
                if accounts.accounts.isEmpty {
                    Text(AccountsCopy.string("accounts.empty"))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                }
                ForEach(accounts.accounts) { account in
                    Button {
                        opened = OpenedAccount(id: account.id)
                    } label: {
                        AccountRow(account: account)
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint(AccountsCopy.string("accounts.row.hint"))
                }
                Button {
                    adding = AddAccountStart()
                } label: {
                    Label(AccountsCopy.string("accounts.add"), systemImage: "plus.circle.fill")
                }
                .disabled(accounts.providers.isEmpty)
            } header: {
                Text(AccountsCopy.string("accounts.list"))
            } footer: {
                SettingsFooter(AccountsCopy.string("accounts.list.footer"))
            }
        }
    }
}

/// One account in the list: its provider, name, address and what it is used for.
struct AccountRow: View {
    let account: Account

    var body: some View {
        HStack(spacing: Spacing.m) {
            AccountProviderIcon(provider: account.provider)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(account.label)
                    .font(.hub.rowTitle)
                    .foregroundStyle(account.paused ? .secondary : .primary)
                Text(account.address)
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Text(AccountsCopy.summary(account))
                    .font(.footnote)
                    .foregroundStyle(account.paused ? Color.hub.statusPendingText : .secondary)
                if let status = AccountsCopy.status(account) {
                    Label(status, systemImage: "exclamationmark.triangle.fill")
                        .font(.footnote)
                        .foregroundStyle(Color.hub.statusAttention)
                }
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.tertiary)
                .accessibilityHidden(true)
        }
        .contentShape(.rect)
        .padding(.vertical, Spacing.xxs)
        .accessibilityElement(children: .combine)
    }
}

struct OpenedAccount: Hashable, Identifiable {
    let id: String
    var showsCalendars = false
}

/// How the add sheet opens: at the provider list, or (demo) further along.
struct AddAccountStart: Identifiable, Hashable {
    let id = UUID()
    var provider: AccountProviderID?
    var flow: SignInFlow?
    var address = ""
}

/// Mock mode only, for screenshots that cannot tap: `-AccountsDemo add|password|microsoft|calendars`
/// opens the add sheet at the provider list, at iCloud's form, at Microsoft's code, or iCloud's
/// calendars.
@MainActor
enum AccountsDemo {
    enum Start {
        case add(AddAccountStart)
        case open(String)
    }

    static func start(model: AppModel, accounts: AccountsModel, arguments: [String] = ProcessInfo.processInfo.arguments) -> Start? {
        guard model.mode.isMock, let index = arguments.firstIndex(of: "-AccountsDemo"), index + 1 < arguments.count else { return nil }
        switch arguments[index + 1] {
        case "add": return .add(AddAccountStart())
        case "password": return .add(AddAccountStart(provider: .icloud, address: "jo@icloud.example.com"))
        case "microsoft":
            return .add(
                AddAccountStart(
                    provider: .microsoft,
                    flow: SignInFlow(
                        id: "f_demo", provider: .microsoft, expiresAt: HubClock.now.addingTimeInterval(14 * 60),
                        userCode: "B7KQ-9XWM", verificationURI: URL(string: "https://microsoft.com/devicelogin"), interval: 3600)))
        case "calendars": return accounts.accounts.first { $0.provider == .icloud }.map { .open($0.id) }
        default: return nil
        }
    }
}

#Preview {
    NavigationStack { SettingsRootView(route: .section(.accounts)) }
        .previewEnvironment()
}
