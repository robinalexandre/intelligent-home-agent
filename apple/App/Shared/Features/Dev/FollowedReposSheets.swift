import HubAPI
import HubCore
import HubDesign
import SwiftUI

// The sheets of the followed repositories: a new account, a sign-in (a device code or a new
// token), an account's repositories to pick from, and what one repository is followed for.

// MARK: A new account

/// How the hub will read a new account.
enum AccountMethod: String, Hashable, CaseIterable {
    case device, token, computers, server

    var auth: DevAccountAuth {
        switch self {
        case .device: .device
        case .token: .token
        case .computers: .computers
        case .server: .server
        }
    }
}

/// "Ajouter un compte": where (GitHub, GitLab, Azure DevOps), on which server or organization,
/// and how the hub reads it. A sign-in shows its code in the same sheet and waits for it.
struct AddRepoAccountSheet: View {
    let providers: [DevProvider]
    var initialProvider: DevProviderKind?
    /// Mock mode only: the sign-in starts as the sheet appears, for screenshots.
    var startsSignIn = false

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var kind: DevProviderKind = .github
    @State private var host = ""
    @State private var org = ""
    @State private var method: AccountMethod = .device
    @State private var token = ""
    @State private var everything = false
    @State private var port = ""
    @State private var localNetwork = false
    @State private var hostProblem: String?
    @State private var portProblem: String?
    @State private var localProblem: String?
    @State private var isWorking = false
    @State private var failure: String?
    @State private var signIn: (account: DevAccount, device: DeviceSignIn)?
    /// One key per account asked for, kept across a retry so the hub adds it once.
    @State private var key = UUID().uuidString.lowercased()
    @State private var started = false

    var body: some View {
        NavigationStack {
            Group {
                if let signIn {
                    DeviceCodePanel(account: signIn.account, device: signIn.device, write: false) { account in
                        model.toasts.show(
                            ToastItem(ReposCopy.string("dev.repos.toast.signed_in \(account.label)"), symbol: "checkmark.circle.fill",
                                      symbolColor: .hub.statusOk, actionTitle: nil))
                        dismiss()
                    }
                } else {
                    form
                }
            }
            .navigationTitle(signIn.map { ReposCopy.string("dev.repos.signin.title \($0.account.label)") } ?? ReposCopy.string("dev.repos.add.title"))
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(signIn == nil ? CommonCopy.cancel : ReposCopy.string("dev.repos.signin.later")) { dismiss() }
                }
                if signIn == nil {
                    ToolbarItem(placement: .confirmationAction) {
                        Button(method == .device ? ReposCopy.string("dev.repos.add.sign_in") : ReposCopy.string("dev.repos.add.confirm")) {
                            Task { await add() }
                        }
                        .disabled(!canAdd || isWorking)
                    }
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 480, minHeight: 560)
        #endif
        .interactiveDismissDisabled(isWorking)
        .task {
            guard !started else { return }
            started = true
            if let initialProvider, providers.contains(where: { $0.kind == initialProvider }) {
                kind = initialProvider
            } else if let first = providers.first {
                kind = first.kind
            }
            method = methods.first ?? .token
            if startsSignIn, method == .device { await add() }
        }
        .onChange(of: kind) {
            host = ""
            org = ""
            token = ""
            port = ""
            localNetwork = false
            clearProblems()
            failure = nil
            method = methods.first ?? .token
        }
        .onChange(of: host) {
            clearProblems()
            if !methods.contains(method) { method = methods.first ?? .token }
        }
        .onChange(of: localNetwork) { clearProblems() }
        .onChange(of: port) { portProblem = nil }
    }

    private var form: some View {
        Form {
            Section {
                Picker(ReposCopy.string("dev.repos.add.provider"), selection: $kind) {
                    ForEach(providers) { provider in
                        Text(provider.label).tag(provider.kind)
                    }
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .listRowBackground(Color.clear)
                .listRowInsets(EdgeInsets())
            }
            if let provider {
                Section {
                    if provider.needsOrg {
                        TextField(ReposCopy.string("dev.repos.add.org"), text: $org, prompt: Text(ReposCopy.string("dev.repos.add.org.placeholder")))
                            .autocorrectionDisabled()
                            #if os(iOS)
                            .textInputAutocapitalization(.never)
                            #endif
                    } else {
                        TextField(ReposCopy.string("dev.repos.add.host"), text: $host, prompt: Text(provider.defaultHost))
                            .autocorrectionDisabled()
                            #if os(iOS)
                            .textInputAutocapitalization(.never)
                            .keyboardType(.URL)
                            #endif
                        if let hostProblem {
                            FieldProblem(text: hostProblem)
                        }
                        if isCustomHost {
                            TextField(ReposCopy.string("dev.repos.add.port"), text: $port, prompt: Text(verbatim: "443"))
                                .autocorrectionDisabled()
                                #if os(iOS)
                                .keyboardType(.numberPad)
                                #endif
                            if let problem = portIsValid ? portProblem : ReposCopy.string("dev.repos.add.port.invalid") {
                                FieldProblem(text: problem)
                            }
                            Toggle(isOn: $localNetwork) {
                                RowText(ReposCopy.string("dev.repos.add.local"), detail: ReposCopy.string("dev.repos.add.local.detail"))
                            }
                            if let localProblem {
                                FieldProblem(text: localProblem)
                            }
                        }
                    }
                } header: {
                    Text(provider.needsOrg ? ReposCopy.string("dev.repos.add.org") : ReposCopy.string("dev.repos.add.host"))
                } footer: {
                    SettingsFooter(
                        provider.needsOrg
                            ? ReposCopy.string("dev.repos.add.org.footer")
                            : ReposCopy.string("dev.repos.add.host.footer \(provider.defaultHost)"))
                }
                Section {
                    ForEach(methods, id: \.self) { option in
                        MethodRow(
                            title: title(option, provider: provider), detail: detail(option), symbol: symbol(option),
                            isSelected: option == method
                        ) { method = option }
                    }
                } header: {
                    Text(ReposCopy.string("dev.repos.add.how"))
                }
                if method == .token {
                    Section {
                        SecureField(ReposCopy.string("dev.repos.add.token"), text: $token, prompt: Text(ReposCopy.string("dev.repos.add.token.placeholder")))
                            .textContentType(.password)
                            .autocorrectionDisabled()
                            #if os(iOS)
                            .textInputAutocapitalization(.never)
                            #endif
                        if let page = ReposCopy.tokenPage(provider, org: org) {
                            Link(destination: page) {
                                Label(ReposCopy.string("dev.repos.add.token.make \(provider.label)"), systemImage: "arrow.up.forward.square")
                            }
                        }
                        if let read = provider.tokenRead, !read.isEmpty {
                            Text(ReposCopy.string("dev.repos.add.token.scopes \(read)"))
                                .font(.hub.footnote)
                                .foregroundStyle(.secondary)
                        }
                    } header: {
                        Text(ReposCopy.string("dev.repos.add.token"))
                    } footer: {
                        SettingsFooter(ReposCopy.string("dev.repos.add.token.footer"))
                    }
                }
                Section {
                    Toggle(ReposCopy.string("dev.repos.add.everything"), isOn: $everything)
                } footer: {
                    SettingsFooter(ReposCopy.string("dev.repos.add.everything.footer"))
                }
                if let failure {
                    Section {
                        SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusAttention, text: failure)
                    }
                }
            }
        }
        .settingsForm()
        .disabled(isWorking)
    }

    private var provider: DevProvider? { providers.first { $0.kind == kind } }

    private var typedHost: String {
        host.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            .replacing("https://", with: "").trimmingCharacters(in: CharacterSet(charactersIn: "/"))
    }

    /// What the provider offers on that host, in the order the sheet proposes them.
    private var methods: [AccountMethod] {
        guard let provider else { return [] }
        var methods: [AccountMethod] = []
        if provider.signsIn(on: typedHost), provider.kind != .ado { methods.append(.device) }
        if provider.viaComputers { methods.append(.computers) }
        methods.append(.token)
        if provider.serverToken, typedHost.isEmpty || typedHost == provider.defaultHost { methods.append(.server) }
        return methods
    }

    private func clearProblems() {
        hostProblem = nil
        portProblem = nil
        localProblem = nil
    }

    /// GitHub Enterprise or a self-managed GitLab: a host the user typed, not the provider's own.
    private var isCustomHost: Bool {
        guard let provider, !provider.needsOrg else { return false }
        return !typedHost.isEmpty && typedHost != provider.defaultHost.lowercased()
    }

    private var portNumber: Int? {
        let text = port.trimmingCharacters(in: .whitespaces)
        return text.isEmpty ? nil : Int(text)
    }

    private var portIsValid: Bool {
        port.trimmingCharacters(in: .whitespaces).isEmpty || portNumber.map { (1...65_535).contains($0) } == true
    }

    private var canAdd: Bool {
        guard let provider else { return false }
        if isCustomHost, !portIsValid { return false }
        if provider.needsOrg, org.trimmingCharacters(in: .whitespaces).isEmpty { return false }
        if method == .token, token.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return false }
        return true
    }

    private func title(_ method: AccountMethod, provider: DevProvider) -> String {
        switch method {
        case .device: ReposCopy.string("dev.repos.add.method.device \(typedHost.isEmpty ? provider.defaultHost : typedHost)")
        case .token: ReposCopy.string("dev.repos.add.method.token")
        case .computers: ReposCopy.string("dev.repos.add.method.computers")
        case .server: ReposCopy.string("dev.repos.add.method.server")
        }
    }

    private func detail(_ method: AccountMethod) -> String {
        switch method {
        case .device: ReposCopy.string("dev.repos.add.method.device.detail")
        case .token: ReposCopy.string("dev.repos.add.method.token.detail")
        case .computers: ReposCopy.string("dev.repos.add.method.computers.detail")
        case .server: ReposCopy.string("dev.repos.add.method.server.detail")
        }
    }

    private func symbol(_ method: AccountMethod) -> String {
        switch method {
        case .device: "person.badge.key"
        case .token: "key"
        case .computers: "laptopcomputer"
        case .server: "server.rack"
        }
    }

    private func add() async {
        guard let provider, canAdd else { return }
        isWorking = true
        failure = nil
        clearProblems()
        defer { isWorking = false }
        let request = NewDevAccount(
            provider: provider.kind, host: provider.needsOrg || typedHost.isEmpty ? nil : typedHost,
            org: provider.needsOrg ? org.trimmingCharacters(in: .whitespaces) : nil, auth: method.auth,
            token: method == .token ? token.trimmingCharacters(in: .whitespacesAndNewlines) : nil, everything: everything,
            localNetwork: isCustomHost && localNetwork ? true : nil, port: isCustomHost ? portNumber : nil)
        do throws(APIError) {
            let created = try await model.repository.client.send(Routes.FollowedRepos.addAccount(request, idempotencyKey: key))
            token = ""
            key = UUID().uuidString.lowercased()
            if let device = created.device {
                signIn = (created.account, device)
            } else {
                model.toasts.show(
                    ToastItem(ReposCopy.string("dev.repos.toast.added \(created.account.label)"), symbol: "checkmark.circle.fill",
                              symbolColor: .hub.statusOk, actionTitle: nil))
                dismiss()
            }
        } catch {
            let shownHost = typedHost.isEmpty ? provider.defaultHost : typedHost
            if let problem = ReposCopy.fieldProblem(error, host: shownHost) {
                key = UUID().uuidString.lowercased()
                switch problem.field {
                case "port" where isCustomHost: portProblem = problem.text
                case "local_network" where isCustomHost: localProblem = problem.text
                case "host": hostProblem = problem.text
                default: failure = problem.text
                }
                return
            }
            if case .invalid = error { key = UUID().uuidString.lowercased() }
            failure = ReposCopy.anyMessage(for: error, host: shownHost)
        }
    }
}

/// What the hub said about one field, right under it.
struct FieldProblem: View {
    let text: String

    var body: some View {
        Label(text, systemImage: "exclamationmark.circle.fill")
            .font(.hub.footnote)
            .foregroundStyle(Color.hub.statusAttentionText)
    }
}

/// One way to read an account: a radio row.
private struct MethodRow: View {
    let title: String
    let detail: String
    let symbol: String
    let isSelected: Bool
    let select: () -> Void

    var body: some View {
        Button(action: select) {
            HStack(alignment: .top, spacing: Spacing.m) {
                Image(systemName: symbol)
                    .foregroundStyle(Color.hub.tint)
                    .frame(width: 24)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(title).foregroundStyle(.primary)
                    Text(detail)
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Image(systemName: isSelected ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(isSelected ? AnyShapeStyle(Color.hub.tint) : AnyShapeStyle(.tertiary))
                    .accessibilityHidden(true)
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? [.isSelected, .isButton] : .isButton)
    }
}

// MARK: Signing in

/// A device sign-in under way: the code, large, to type on the host's page; the hub is asked
/// every `interval` seconds until the user confirms there, refuses, or the code expires.
struct DeviceCodePanel: View {
    let account: DevAccount
    let device: DeviceSignIn
    let write: Bool
    let done: (DevAccount) -> Void

    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    @State private var current: DeviceSignIn?
    @State private var state: DeviceSignInState = .pending
    @State private var isRestarting = false
    @State private var failure: String?

    private var shown: DeviceSignIn { current ?? device }

    var body: some View {
        Form {
            Section {
                VStack(spacing: Spacing.l) {
                    Text(ReposCopy.string("dev.repos.signin.step \(hostName)"))
                        .font(.hub.body)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(shown.userCode)
                        .font(.system(.largeTitle, design: .monospaced, weight: .bold))
                        .tracking(2)
                        .textSelection(.enabled)
                        .minimumScaleFactor(0.5)
                        .lineLimit(1)
                        .accessibilityLabel(ReposCopy.string("dev.repos.signin.code"))
                        .accessibilityValue(shown.userCode.map(String.init).joined(separator: " "))
                    HStack(spacing: Spacing.m) {
                        Button(CommonCopy.copy, systemImage: "doc.on.doc") {
                            SettingsAppInfo.copyToPasteboard(shown.userCode)
                            model.toasts.show(ToastItem(CommonCopy.copied, symbol: "doc.on.doc", actionTitle: nil, duration: 2))
                        }
                        .buttonStyle(.bordered)
                        if let page = shown.pageURL {
                            Button(ReposCopy.string("dev.repos.signin.open \(hostName)"), systemImage: "safari") { openURL(page) }
                                .buttonStyle(.borderedProminent)
                                .tint(Color.hub.tint)
                        }
                    }
                    .controlSize(.large)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, Spacing.m)
            }
            Section {
                switch state {
                case .pending, .unknown:
                    HStack(spacing: Spacing.m) {
                        ProgressView()
                        Text(ReposCopy.string("dev.repos.signin.waiting"))
                            .font(.hub.rowContext)
                            .foregroundStyle(.secondary)
                    }
                case .expired, .denied, .none:
                    SettingsNotice(
                        symbol: "exclamationmark.circle.fill", tone: .hub.statusAttention, text: ended,
                        action: (ReposCopy.string("dev.repos.signin.again"), { Task { await restart() } }))
                case .done:
                    SettingsNotice(symbol: "checkmark.circle.fill", tone: .hub.statusOk, text: ReposCopy.string("dev.repos.toast.signed_in \(account.label)"))
                }
                if let failure {
                    SettingsNotice(symbol: "exclamationmark.triangle.fill", tone: .hub.statusPending, text: failure)
                }
            } footer: {
                SettingsFooter(ReposCopy.string("dev.repos.signin.footer"))
            }
        }
        .settingsForm()
        .task(id: shown.userCode) { await poll() }
    }

    private var hostName: String { shown.pageURL?.host() ?? account.host }

    private var ended: String {
        switch state {
        case .expired: ReposCopy.string("dev.repos.signin.expired")
        case .denied: ReposCopy.string("dev.repos.signin.denied")
        default: ReposCopy.string("dev.repos.signin.none")
        }
    }

    private func poll() async {
        state = .pending
        while !Task.isCancelled {
            try? await Task.sleep(for: .seconds(shown.interval))
            guard !Task.isCancelled else { return }
            do throws(APIError) {
                let answer = try await model.repository.client.send(Routes.FollowedRepos.pollSignIn(account: account.id))
                failure = nil
                if answer.state == .unknown { continue }
                state = answer.state
                if answer.state == .done {
                    done(answer.account)
                    return
                }
                if answer.state.isFinal { return }
            } catch {
                // A poll that failed is asked again at the next interval; the hub keeps the sign-in.
                failure = ReposCopy.anyMessage(for: error, host: account.host)
            }
        }
    }

    private func restart() async {
        isRestarting = true
        defer { isRestarting = false }
        do throws(APIError) {
            current = try await model.repository.client.send(Routes.FollowedRepos.signIn(account: account.id, write: write)).device
            failure = nil
        } catch {
            failure = ReposCopy.anyMessage(for: error, host: account.host)
        }
    }
}

/// "Se reconnecter" or "Donner un nouveau jeton" on an account: a device sign-in where the
/// provider has one on that host (with the write scopes when actions are allowed), else a token.
struct AccountSignInSheet: View {
    let account: DevAccount
    let provider: DevProvider?
    let write: Bool

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var device: DeviceSignIn?
    @State private var token = ""
    @State private var isWorking = false
    @State private var failure: String?

    private var signsIn: Bool { account.auth == .device && provider?.signsIn(on: account.host) == true }

    var body: some View {
        NavigationStack {
            Group {
                if let device {
                    DeviceCodePanel(account: account, device: device, write: write) { signed in
                        model.toasts.show(
                            ToastItem(ReposCopy.string("dev.repos.toast.signed_in \(signed.label)"), symbol: "checkmark.circle.fill",
                                      symbolColor: .hub.statusOk, actionTitle: nil))
                        dismiss()
                    }
                } else if signsIn {
                    Form {
                        Section {
                            if let failure {
                                SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusAttention, text: failure)
                            } else {
                                HStack(spacing: Spacing.m) {
                                    ProgressView()
                                    Text(CommonCopy.preparing).foregroundStyle(.secondary)
                                }
                            }
                        }
                    }
                    .settingsForm()
                } else {
                    tokenForm
                }
            }
            .navigationTitle(
                signsIn ? ReposCopy.string("dev.repos.signin.title \(account.label)") : ReposCopy.string("dev.repos.token.title \(account.label)"))
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(device == nil ? CommonCopy.cancel : ReposCopy.string("dev.repos.signin.later")) { dismiss() }
                }
                if !signsIn {
                    ToolbarItem(placement: .confirmationAction) {
                        Button(CommonCopy.save) { Task { await saveToken() } }
                            .disabled(token.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || isWorking)
                    }
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 480, minHeight: 480)
        #endif
        .task {
            guard signsIn, device == nil else { return }
            do throws(APIError) {
                device = try await model.repository.client.send(Routes.FollowedRepos.signIn(account: account.id, write: write)).device
            } catch {
                failure = ReposCopy.anyMessage(for: error, host: account.host)
            }
        }
    }

    private var tokenForm: some View {
        Form {
            Section {
                SecureField(ReposCopy.string("dev.repos.add.token"), text: $token, prompt: Text(ReposCopy.string("dev.repos.add.token.placeholder")))
                    .textContentType(.password)
                    .autocorrectionDisabled()
                    #if os(iOS)
                    .textInputAutocapitalization(.never)
                    #endif
                if let provider, let page = ReposCopy.tokenPage(provider, org: account.org) {
                    Link(destination: page) {
                        Label(ReposCopy.string("dev.repos.add.token.make \(provider.label)"), systemImage: "arrow.up.forward.square")
                    }
                }
                if let scopes = write ? provider?.tokenWrite : provider?.tokenRead, !scopes.isEmpty {
                    Text(ReposCopy.string("dev.repos.add.token.scopes \(scopes)"))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                }
            } footer: {
                SettingsFooter(ReposCopy.string("dev.repos.add.token.footer"))
            }
            if let failure {
                Section {
                    SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusAttention, text: failure)
                }
            }
        }
        .settingsForm()
        .disabled(isWorking)
    }

    private func saveToken() async {
        isWorking = true
        defer { isWorking = false }
        do throws(APIError) {
            let update = DevAccountUpdate(token: token.trimmingCharacters(in: .whitespacesAndNewlines))
            let saved = try await model.repository.client.send(Routes.FollowedRepos.updateAccount(account.id, update)).account
            token = ""
            model.toasts.show(
                ToastItem(ReposCopy.string("dev.repos.toast.signed_in \(saved.label)"), symbol: "checkmark.circle.fill",
                          symbolColor: .hub.statusOk, actionTitle: nil))
            dismiss()
        } catch {
            failure = ReposCopy.anyMessage(for: error, host: account.host)
        }
    }
}

// MARK: Picking repositories

/// What an account reaches, searched on the hub and here, each ticked to follow it (pull
/// requests, CI runs and issues) or unticked to stop.
struct RepoPickerSheet: View {
    let account: DevAccount
    var initialQuery = ""

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var query = ""
    @State private var reached: [ProviderRepo] = []
    @State private var loaded = false
    @State private var error: APIError?
    @State private var working: Set<String> = []
    @State private var started = false

    var body: some View {
        NavigationStack {
            List {
                if let error {
                    Section {
                        SettingsNotice(
                            symbol: "exclamationmark.circle.fill", tone: .hub.statusPending,
                            text: ReposCopy.anyMessage(for: error, host: account.host))
                    }
                } else if !loaded {
                    Section { ProgressView().frame(maxWidth: .infinity) }
                } else if shown.isEmpty {
                    Section {
                        Text(ReposCopy.string("dev.repos.pick.empty"))
                            .font(.hub.rowContext)
                            .foregroundStyle(.secondary)
                    }
                }
                if !shown.isEmpty {
                    Section {
                        ForEach(shown) { repo in
                            PickRow(repo: repo, isWorking: working.contains(repo.path)) { Task { await toggle(repo) } }
                        }
                    } footer: {
                        SettingsFooter(ReposCopy.string("dev.repos.pick.footer"))
                    }
                }
            }
            #if os(iOS)
            .listStyle(.insetGrouped)
            #endif
            .navigationTitle(account.label)
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .searchable(text: $query, prompt: Text(ReposCopy.string("dev.repos.pick.search")))
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(CommonCopy.done) { dismiss() }
                }
            }
            .task(id: query) {
                if !started {
                    started = true
                    if !initialQuery.isEmpty, query.isEmpty {
                        query = initialQuery
                        return
                    }
                } else {
                    try? await Task.sleep(for: .milliseconds(350))
                    guard !Task.isCancelled else { return }
                }
                await load()
            }
        }
        #if os(macOS)
        .frame(minWidth: 480, minHeight: 600)
        #endif
    }

    private var words: [String] {
        query.lowercased().split(whereSeparator: \.isWhitespace).map(String.init)
    }

    /// The hub puts the matches first; the list shows only them while a search is typed.
    private var shown: [ProviderRepo] {
        guard !words.isEmpty else { return reached }
        return reached.filter { repo in words.allSatisfy { repo.path.lowercased().contains($0) } }
    }

    private func load() async {
        do throws(APIError) {
            reached = try await model.repository.client.send(Routes.FollowedRepos.providerRepos(account: account.id, query: query)).repos
            error = nil
        } catch {
            if case .cancelled = error { return }
            self.error = error
        }
        loaded = true
    }

    private func toggle(_ repo: ProviderRepo) async {
        guard let index = reached.firstIndex(where: { $0.path == repo.path }) else { return }
        working.insert(repo.path)
        defer { working.remove(repo.path) }
        let client = model.repository.client
        do throws(APIError) {
            if let followed = repo.followed {
                _ = try await client.send(Routes.FollowedRepos.unfollow(followed.id))
                reached[index].followed = nil
            } else {
                let request = FollowRepoRequest(account: account.id, path: repo.path, url: repo.url.isEmpty ? nil : repo.url)
                reached[index].followed = try await client.send(Routes.FollowedRepos.follow(request)).repo
            }
        } catch {
            model.toasts.show(
                ToastItem(ReposCopy.anyMessage(for: error, host: account.host), symbol: "exclamationmark.triangle.fill", actionTitle: nil))
        }
    }
}

/// A repository the account reaches: ticked when followed.
private struct PickRow: View {
    let repo: ProviderRepo
    let isWorking: Bool
    let toggle: () -> Void

    var body: some View {
        Button(action: toggle) {
            HStack(alignment: .top, spacing: Spacing.m) {
                Image(systemName: repo.followed != nil ? "checkmark.circle.fill" : "circle")
                    .font(.title3)
                    .foregroundStyle(repo.followed != nil ? AnyShapeStyle(Color.hub.tint) : AnyShapeStyle(.tertiary))
                    .contentTransition(.symbolEffect(.replace))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    HStack(spacing: Spacing.xs) {
                        Text(repo.name).font(.hub.rowTitle).foregroundStyle(.primary)
                        if repo.isPrivate {
                            Image(systemName: "lock.fill")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                                .accessibilityLabel(ReposCopy.string("dev.repos.pick.private"))
                        }
                        if repo.archived {
                            Chip(ReposCopy.string("dev.repos.pick.archived"), tone: .neutral, size: .small)
                        }
                    }
                    Text(repo.path)
                        .font(.hub.ref(.footnote))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                    if let description = repo.description, !description.isEmpty {
                        Text(description)
                            .font(.hub.footnote)
                            .foregroundStyle(.secondary)
                            .lineLimit(2)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                if isWorking { ProgressView().controlSize(.small) }
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(isWorking)
        .accessibilityElement(children: .combine)
        .accessibilityValue(ReposCopy.string(repo.followed != nil ? "dev.repos.pick.followed" : "dev.repos.pick.not_followed"))
        .accessibilityAddTraits(repo.followed != nil ? [.isSelected, .isButton] : .isButton)
    }
}

// MARK: One repository

/// What a followed repository is followed for (only what its provider offers), whether it is
/// paused, and "Ne plus suivre". Each switch is sent at once and put back on a refusal.
struct FollowedRepoSheet: View {
    let kinds: [FollowKind]
    let accountPaused: Bool
    let everything: Bool
    let changed: (FollowedRepo) -> Void
    let removed: () -> Void

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var repo: FollowedRepo
    @State private var isWorking = false
    @State private var confirmsRemoval = false

    init(
        repo: FollowedRepo, kinds: [FollowKind], accountPaused: Bool, everything: Bool,
        changed: @escaping (FollowedRepo) -> Void, removed: @escaping () -> Void
    ) {
        _repo = State(initialValue: repo)
        self.kinds = kinds
        self.accountPaused = accountPaused
        self.everything = everything
        self.changed = changed
        self.removed = removed
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        Text(repo.path)
                            .font(.hub.ref(.body))
                            .textSelection(.enabled)
                        if let url = URL(string: repo.url), url.scheme?.lowercased() == "https" {
                            Link(destination: url) {
                                Label(CommonCopy.open, systemImage: "safari").font(.hub.rowContext)
                            }
                        }
                    }
                }
                Section {
                    ForEach(kinds, id: \.self) { kind in
                        Toggle(isOn: followBinding(kind)) {
                            Label {
                                RowText(ReposCopy.kind(kind), detail: ReposCopy.kindDetail(kind))
                            } icon: {
                                Image(systemName: ReposCopy.kindSymbol(kind)).foregroundStyle(Color.hub.tint)
                            }
                        }
                    }
                } header: {
                    Text(ReposCopy.string("dev.repos.repo.what"))
                }
                Section {
                    Toggle(isOn: pausedBinding) {
                        RowText(ReposCopy.string("dev.repos.repo.follow"))
                    }
                    .disabled(accountPaused)
                } footer: {
                    if accountPaused { SettingsFooter(ReposCopy.string("dev.repos.repo.account_paused")) }
                }
                Section {
                    Button(ReposCopy.string("dev.repos.repo.remove"), systemImage: "minus.circle", role: .destructive) {
                        confirmsRemoval = true
                    }
                } footer: {
                    if everything { SettingsFooter(ReposCopy.string("dev.repos.repo.remove.everything")) }
                }
            }
            .settingsForm()
            .disabled(isWorking)
            .navigationTitle(repo.name)
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(CommonCopy.done) { dismiss() }
                }
            }
            .confirmationDialog(
                ReposCopy.string("dev.repos.repo.remove.title \(repo.name)"), isPresented: $confirmsRemoval, titleVisibility: .visible
            ) {
                Button(ReposCopy.string("dev.repos.repo.remove"), role: .destructive) { Task { await remove() } }
                Button(CommonCopy.cancel, role: .cancel) {}
            }
        }
        #if os(macOS)
        .frame(minWidth: 460, minHeight: 520)
        #endif
    }

    private func followBinding(_ kind: FollowKind) -> Binding<Bool> {
        Binding { repo.follow[kind] } set: { on in
            var follow = repo.follow
            follow[kind] = on
            Task { await update(FollowedRepoUpdate(follow: follow)) { $0.follow = follow } }
        }
    }

    private var pausedBinding: Binding<Bool> {
        Binding { !repo.paused } set: { on in
            Task { await update(FollowedRepoUpdate(paused: !on)) { $0.paused = !on } }
        }
    }

    private func update(_ update: FollowedRepoUpdate, applying change: (inout FollowedRepo) -> Void) async {
        let before = repo
        change(&repo)
        isWorking = true
        defer { isWorking = false }
        do throws(APIError) {
            repo = try await model.repository.client.send(Routes.FollowedRepos.updateRepo(repo.id, update)).repo
            changed(repo)
        } catch {
            repo = before
            model.toasts.show(
                ToastItem(ReposCopy.anyMessage(for: error, host: repo.path), symbol: "exclamationmark.triangle.fill", actionTitle: nil))
        }
    }

    private func remove() async {
        isWorking = true
        defer { isWorking = false }
        do throws(APIError) {
            _ = try await model.repository.client.send(Routes.FollowedRepos.unfollow(repo.id))
            removed()
            model.toasts.show(ToastItem(ReposCopy.string("dev.repos.toast.unfollowed \(repo.name)"), symbol: "minus.circle", actionTitle: nil))
            dismiss()
        } catch {
            model.toasts.show(
                ToastItem(ReposCopy.anyMessage(for: error, host: repo.path), symbol: "exclamationmark.triangle.fill", actionTitle: nil))
        }
    }
}
