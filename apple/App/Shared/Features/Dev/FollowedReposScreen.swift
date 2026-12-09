import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Followed repositories (docs/hub-api.md §29): the accounts the hub reads GitHub, GitLab and
/// Azure DevOps with, and per account the repositories the dev activity follows, for what. Each
/// account is paused, opened to actions (off by default) or set to follow everything; a
/// repository is picked from what the account reaches, or typed for an account read through the
/// computers. Like Réglages › Assistant, it reads and writes the hub directly, with no cache: a
/// token is typed once in a secure field, sent once, and kept nowhere on the device.
struct FollowedReposScreen: View {
    var opening: ReposOpening?

    @Environment(AppModel.self) private var model
    @State private var page: DevAccountsPage?
    @State private var repos: [FollowedRepo] = []
    @State private var loaded = false
    @State private var error: APIError?
    @State private var sheet: ReposSheet?
    @State private var removing: DevAccount?
    @State private var working: Set<String> = []
    /// Why the hub refused the local network of an account, by account id.
    @State private var localProblems: [String: String] = [:]
    @State private var typedPaths: [String: String] = [:]
    @State private var opened = false

    var body: some View {
        Form {
            if let error {
                Section {
                    if case .notFound = error {
                        SettingsNotice(symbol: "info.circle", tone: .secondary, text: ReposCopy.string("dev.repos.unavailable"))
                    } else {
                        SettingsErrorRow(error: error) {
                            self.error = nil
                            Task { await load() }
                        }
                    }
                }
            }
            if !loaded && error == nil {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
            if let page {
                Section {
                    Text(ReposCopy.string("dev.repos.intro"))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                        .listRowBackground(Color.clear)
                }
                if page.knownAccounts.isEmpty {
                    Section {
                        SettingsNotice(symbol: "folder.badge.plus", tone: .hub.tint, text: ReposCopy.string("dev.repos.empty"))
                    }
                }
                ForEach(page.knownAccounts) { account in
                    accountSection(account, provider: page.provider(account.provider))
                }
                Section {
                    Button(ReposCopy.string("dev.repos.add"), systemImage: "plus.circle.fill") {
                        sheet = .add(provider: nil, signIn: false)
                    }
                    .accessibilityIdentifier("repos.add")
                } footer: {
                    SettingsFooter(ReposCopy.string("dev.repos.off_note"))
                }
            }
        }
        .settingsForm()
        .navigationTitle(Place.repos.title)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.automatic)
        #endif
        .task {
            await load()
            openOnce()
        }
        .refreshable { await load() }
        .sheet(item: $sheet, onDismiss: { Task { await load() } }) { sheet in
            sheetContent(sheet)
                .environment(model)
        }
        .confirmationDialog(
            removing.map { ReposCopy.string("dev.repos.remove.title \($0.label)") } ?? "", isPresented: isRemoving,
            titleVisibility: .visible, presenting: removing
        ) { account in
            Button(ReposCopy.string("dev.repos.remove.confirm"), role: .destructive) { Task { await remove(account) } }
            Button(CommonCopy.cancel, role: .cancel) {}
        } message: { _ in
            Text(ReposCopy.string("dev.repos.remove.message"))
        }
    }

    // MARK: An account

    @ViewBuilder
    private func accountSection(_ account: DevAccount, provider: DevProvider?) -> some View {
        let kinds = provider?.followKinds ?? [.prs, .ci, .issues]
        let mine = repos.filter { $0.account == account.id }
        Section {
            AccountHeader(account: account)
            if account.needsSignIn {
                SettingsNotice(
                    symbol: "exclamationmark.circle.fill", tone: .hub.statusAttention,
                    text: account.error == .tokenRefused
                        ? ReposCopy.string("dev.repos.account.token_refused \(account.label)")
                        : ReposCopy.string("dev.repos.account.signed_out"),
                    action: (signInTitle(account, provider: provider), { sheet = .signIn(account: account.id, write: account.write) }))
            }
            Toggle(isOn: binding(account, \.paused, inverted: true) { DevAccountUpdate(paused: !$0) }) {
                RowText(ReposCopy.string("dev.repos.account.follow"), detail: account.paused ? ReposCopy.string("dev.repos.account.paused.detail") : nil)
            }
            Toggle(isOn: binding(account, \.everything) { DevAccountUpdate(everything: $0) }) {
                RowText(ReposCopy.string("dev.repos.account.everything"), detail: ReposCopy.string("dev.repos.account.everything.detail"))
            }
            if account.isCustomHost(of: provider) {
                Toggle(isOn: binding(account, \.localNetwork) { DevAccountUpdate(localNetwork: $0) }) {
                    RowText(ReposCopy.string("dev.repos.add.local"), detail: ReposCopy.string("dev.repos.add.local.detail"))
                }
                if let problem = localProblems[account.id] {
                    FieldProblem(text: problem)
                }
            }
            if !account.isThroughComputers {
                Toggle(isOn: binding(account, \.write) { DevAccountUpdate(write: $0) }) {
                    RowText(ReposCopy.string("dev.repos.account.write"), detail: ReposCopy.string("dev.repos.account.write.detail"))
                }
                if account.write && account.writeNeedsSignIn {
                    SettingsNotice(
                        symbol: "lock.open", tone: .hub.statusPending, text: ReposCopy.string("dev.repos.account.write_needs_sign_in"),
                        action: (ReposCopy.string("dev.repos.account.write_sign_in"), { sheet = .signIn(account: account.id, write: true) }))
                }
            }
        } header: {
            Label(account.label, systemImage: ReposCopy.symbol(account.provider))
        }
        .disabled(working.contains(account.id))

        Section {
            if mine.isEmpty {
                Text(ReposCopy.string(account.everything ? "dev.repos.account.none_everything" : "dev.repos.account.none"))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
            }
            ForEach(mine) { repo in
                Button {
                    sheet = .repo(id: repo.id)
                } label: {
                    RepoRow(repo: repo, kinds: kinds)
                }
                .buttonStyle(.plain)
                .swipeActions(edge: .trailing, allowsFullSwipe: false) {
                    Button(ReposCopy.string("dev.repos.repo.remove"), systemImage: "minus.circle", role: .destructive) {
                        Task { await unfollow(repo) }
                    }
                }
                .contextMenu {
                    Button(ReposCopy.string("dev.repos.repo.remove"), systemImage: "minus.circle", role: .destructive) {
                        Task { await unfollow(repo) }
                    }
                }
                .accessibilityAction(named: ReposCopy.string("dev.repos.repo.remove")) { Task { await unfollow(repo) } }
            }
            if account.isThroughComputers {
                TypedPathRow(path: typedBinding(account.id), isWorking: working.contains("path-\(account.id)")) {
                    Task { await followTyped(account) }
                }
            } else {
                Button(ReposCopy.string("dev.repos.account.choose"), systemImage: "checklist") {
                    sheet = .pick(account: account.id, query: nil)
                }
                .disabled(account.needsSignIn)
            }
            Button(ReposCopy.string("dev.repos.account.remove"), systemImage: "trash", role: .destructive) { removing = account }
        } header: {
            Text(ReposCopy.string("dev.repos.account.repos"))
        } footer: {
            if account.isThroughComputers { SettingsFooter(ReposCopy.string("dev.repos.account.type_path.footer")) }
        }
    }

    private func signInTitle(_ account: DevAccount, provider: DevProvider?) -> String {
        account.auth == .device && provider?.signsIn(on: account.host) == true
            ? ReposCopy.string("dev.repos.account.sign_in_again")
            : ReposCopy.string("dev.repos.account.new_token")
    }

    @ViewBuilder
    private func sheetContent(_ sheet: ReposSheet) -> some View {
        switch sheet {
        case .add(let provider, let signIn):
            AddRepoAccountSheet(
                providers: page?.knownProviders ?? [], initialProvider: provider.flatMap(DevProviderKind.init(rawValue:)),
                startsSignIn: signIn && model.mode.isMock)
        case .signIn(let id, let write):
            if let account = page?.accounts.first(where: { $0.id == id }) {
                AccountSignInSheet(account: account, provider: page?.provider(account.provider), write: write)
            }
        case .pick(let id, let query):
            if let account = page?.accounts.first(where: { $0.id == id }) {
                RepoPickerSheet(account: account, initialQuery: query ?? "")
            }
        case .repo(let id):
            if let repo = repos.first(where: { $0.id == id }) {
                let account = page?.accounts.first { $0.id == repo.account }
                FollowedRepoSheet(
                    repo: repo, kinds: page?.provider(repo.provider)?.followKinds ?? [.prs, .ci, .issues],
                    accountPaused: account?.paused ?? false, everything: account?.everything ?? false
                ) { changed in
                    if let index = repos.firstIndex(where: { $0.id == changed.id }) { repos[index] = changed }
                } removed: {
                    repos.removeAll { $0.id == id }
                }
            }
        }
    }

    private var isRemoving: Binding<Bool> {
        Binding { removing != nil } set: { if !$0 { removing = nil } }
    }

    private func typedBinding(_ id: String) -> Binding<String> {
        Binding { typedPaths[id] ?? "" } set: { typedPaths[id] = $0 }
    }

    /// A switch of an account: it answers at once, and a refusal puts it back.
    private func binding(
        _ account: DevAccount, _ key: WritableKeyPath<DevAccount, Bool>, inverted: Bool = false,
        update: @escaping (Bool) -> DevAccountUpdate
    ) -> Binding<Bool> {
        Binding {
            let value = page?.accounts.first { $0.id == account.id }?[keyPath: key] ?? account[keyPath: key]
            return inverted ? !value : value
        } set: { shown in
            Task { await change(account, key, to: inverted ? !shown : shown, update: update(shown)) }
        }
    }

    // MARK: Hub

    private var client: any HubClientProtocol { model.repository.client }

    private func load() async {
        do throws(APIError) {
            let accounts = try await client.send(Routes.FollowedRepos.accounts())
            let followed = try await client.send(Routes.FollowedRepos.repos())
            page = accounts
            repos = followed.repos
            error = nil
        } catch {
            self.error = error
        }
        loaded = true
    }

    /// `hub://repos/<account>` or `hub://repos/add` opens its sheet once, over the loaded list.
    private func openOnce() {
        guard !opened, let opening, page != nil else { return }
        opened = true
        switch opening {
        case .pick(let account, let query): sheet = .pick(account: account, query: query)
        case .add(let provider, let signIn): sheet = .add(provider: provider, signIn: signIn)
        }
    }

    private func change(_ account: DevAccount, _ key: WritableKeyPath<DevAccount, Bool>, to value: Bool, update: DevAccountUpdate) async {
        guard let index = page?.accounts.firstIndex(where: { $0.id == account.id }) else { return }
        let before = page?.accounts[index]
        page?.accounts[index][keyPath: key] = value
        working.insert(account.id)
        defer { working.remove(account.id) }
        do throws(APIError) {
            let saved = try await client.send(Routes.FollowedRepos.updateAccount(account.id, update)).account
            if let index = page?.accounts.firstIndex(where: { $0.id == account.id }) { page?.accounts[index] = saved }
            if key == \DevAccount.localNetwork { localProblems[account.id] = nil }
            if key == \DevAccount.paused { await reloadRepos() }
        } catch {
            if let before, let index = page?.accounts.firstIndex(where: { $0.id == account.id }) { page?.accounts[index] = before }
            if key == \DevAccount.localNetwork, let problem = ReposCopy.fieldProblem(error, host: account.host) {
                localProblems[account.id] = problem.text
            } else {
                showFailure(error, host: account.host)
            }
        }
    }

    private func reloadRepos() async {
        if let followed = try? await client.send(Routes.FollowedRepos.repos()) {
            repos = followed.repos
            for fresh in followed.accounts {
                if let index = page?.accounts.firstIndex(where: { $0.id == fresh.id }) { page?.accounts[index] = fresh }
            }
        }
    }

    private func unfollow(_ repo: FollowedRepo) async {
        working.insert(repo.id)
        defer { working.remove(repo.id) }
        do throws(APIError) {
            _ = try await client.send(Routes.FollowedRepos.unfollow(repo.id))
            withAnimation { repos.removeAll { $0.id == repo.id } }
            model.toasts.show(ToastItem(ReposCopy.string("dev.repos.toast.unfollowed \(repo.name)"), symbol: "minus.circle", actionTitle: nil))
            await reloadRepos()
        } catch {
            showFailure(error, host: repo.path)
        }
    }

    private func followTyped(_ account: DevAccount) async {
        let path = (typedPaths[account.id] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard !path.isEmpty else { return }
        let key = "path-\(account.id)"
        working.insert(key)
        defer { working.remove(key) }
        do throws(APIError) {
            let repo = try await client.send(Routes.FollowedRepos.follow(FollowRepoRequest(account: account.id, path: path))).repo
            typedPaths[account.id] = nil
            withAnimation {
                repos.removeAll { $0.id == repo.id }
                repos.append(repo)
            }
            model.toasts.show(ToastItem(ReposCopy.string("dev.repos.toast.followed \(repo.name)"), symbol: "checkmark.circle", actionTitle: nil))
        } catch {
            showFailure(error, host: account.host)
        }
    }

    private func remove(_ account: DevAccount) async {
        working.insert(account.id)
        defer { working.remove(account.id) }
        do throws(APIError) {
            _ = try await client.send(Routes.FollowedRepos.removeAccount(account.id))
            withAnimation {
                page?.accounts.removeAll { $0.id == account.id }
                repos.removeAll { $0.account == account.id }
            }
            model.toasts.show(ToastItem(ReposCopy.string("dev.repos.toast.removed \(account.label)"), symbol: "trash", actionTitle: nil))
        } catch {
            showFailure(error, host: account.host)
        }
    }

    private func showFailure(_ error: APIError, host: String) {
        model.toasts.show(
            ToastItem(ReposCopy.anyMessage(for: error, host: host), symbol: "exclamationmark.triangle.fill", actionTitle: nil))
    }
}

/// The sheets the screen opens over itself.
enum ReposSheet: Identifiable, Hashable {
    case add(provider: String?, signIn: Bool)
    case signIn(account: String, write: Bool)
    case pick(account: String, query: String?)
    case repo(id: String)

    var id: Self { self }
}

/// An account: its provider, where it is, how the hub reads it, and its state in chips.
private struct AccountHeader: View {
    let account: DevAccount

    var body: some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            Image(systemName: ReposCopy.symbol(account.provider))
                .font(.system(.subheadline, weight: .semibold))
                .foregroundStyle(Color.hub.tint)
                .frame(width: 32, height: 32)
                .background(Color.hub.tint.opacity(0.14), in: .rect(cornerRadius: Radius.control, style: .continuous))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(ReposCopy.place(account))
                    .font(.hub.rowTitle)
                Text(ReposCopy.auth(account))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
                if !chips.isEmpty {
                    FlowLayout(spacing: Spacing.xs, lineSpacing: Spacing.xs) {
                        ForEach(chips, id: \.title) { chip in
                            Chip(chip.title, symbol: chip.symbol, tone: chip.tone, size: .small)
                        }
                    }
                    .padding(.top, Spacing.xxs)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.vertical, Spacing.xxs)
        .accessibilityElement(children: .combine)
    }

    private var chips: [(title: String, symbol: String, tone: Chip.Tone)] {
        var chips: [(title: String, symbol: String, tone: Chip.Tone)] = []
        if account.paused { chips.append((ReposCopy.string("dev.repos.chip.paused"), "pause.circle", .status(.waiting))) }
        switch account.error {
        case .signedOut?: chips.append((ReposCopy.string("dev.repos.chip.signed_out"), "person.crop.circle.badge.exclamationmark", .status(.attention)))
        case .tokenRefused?: chips.append((ReposCopy.string("dev.repos.chip.token_refused"), "key", .status(.attention)))
        default: break
        }
        if account.signingIn { chips.append((ReposCopy.string("dev.repos.chip.signing_in"), "hourglass", .status(.running))) }
        if account.write { chips.append((ReposCopy.string("dev.repos.chip.write"), "hand.tap", .status(.ready))) }
        if account.everything { chips.append((ReposCopy.string("dev.repos.chip.everything"), "square.stack.3d.up", .neutral)) }
        return chips
    }
}

/// A followed repository: its name, its path, and what it is followed for.
private struct RepoRow: View {
    let repo: FollowedRepo
    let kinds: [FollowKind]

    var body: some View {
        HStack(spacing: Spacing.m) {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(repo.name)
                    .font(.hub.rowTitle)
                    .foregroundStyle(repo.paused ? .secondary : .primary)
                Text(repo.path)
                    .font(.hub.ref(.footnote))
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Text(repo.paused ? ReposCopy.string("dev.repos.repo.paused") : ReposCopy.follows(repo.follow, among: kinds))
                    .font(.hub.footnote)
                    .foregroundStyle(repo.paused ? Color.hub.statusPendingText : .secondary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Image(systemName: "chevron.forward")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.tertiary)
                .accessibilityHidden(true)
        }
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
    }
}

/// An account read through the computers has no list to pick from: its paths are typed.
private struct TypedPathRow: View {
    @Binding var path: String
    let isWorking: Bool
    let follow: () -> Void

    var body: some View {
        HStack(spacing: Spacing.s) {
            TextField(ReposCopy.string("dev.repos.account.type_path"), text: $path)
                .font(.hub.ref(.body))
                .autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never)
                .keyboardType(.URL)
                #endif
                .onSubmit(follow)
            Button(ReposCopy.string("dev.repos.account.follow_path"), action: follow)
                .buttonStyle(.borderless)
                .font(.hub.rowContext.weight(.semibold))
                .disabled(isWorking || path.trimmingCharacters(in: .whitespaces).isEmpty)
        }
    }
}

/// A row's title and, under it, what it means.
struct RowText: View {
    let title: String
    let detail: String?

    init(_ title: String, detail: String? = nil) {
        self.title = title
        self.detail = detail
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xxs) {
            Text(title)
            if let detail {
                Text(detail)
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

#Preview {
    NavigationStack { FollowedReposScreen() }
        .previewEnvironment()
}
