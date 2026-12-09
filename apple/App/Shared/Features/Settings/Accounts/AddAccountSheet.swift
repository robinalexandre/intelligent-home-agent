import AuthenticationServices
import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Ajouter un compte: the provider, then what to use from it and the sign-in. A password goes
/// to the hub in one request and is cleared here right after; Google's page gives this app a
/// code the hub exchanges itself; Microsoft's sign-in is a code the user types on its page while
/// the hub waits. The app never holds a token.
struct AddAccountSheet: View {
    let accounts: AccountsModel
    let start: AddAccountStart
    let done: (Account) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var path: [AddAccountStep] = []

    var body: some View {
        NavigationStack(path: $path) {
            List {
                Section {
                    ForEach(accounts.providers) { provider in
                        Button {
                            path.append(.setup(provider))
                        } label: {
                            ProviderRow(provider: provider)
                        }
                        .buttonStyle(.plain)
                    }
                } footer: {
                    SettingsFooter(AccountsCopy.string("accounts.providers.footer"))
                }
            }
            .navigationTitle(AccountsCopy.string("accounts.add"))
            .navigationDestination(for: AddAccountStep.self) { step in
                switch step {
                case .setup(let provider):
                    AccountSetupView(accounts: accounts, provider: provider, address: start.address, done: finish) { flow in
                        path.append(.code(provider, flow))
                    }
                case .code(let provider, let flow):
                    DeviceCodeView(accounts: accounts, provider: provider, flow: flow, done: finish) {
                        path.removeLast()
                    }
                }
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.cancel) { dismiss() }
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 520, idealWidth: 560, minHeight: 600, idealHeight: 680)
        #endif
        .task {
            guard path.isEmpty, let id = start.provider, let provider = accounts.provider(id) else { return }
            path = [.setup(provider)]
            if let flow = start.flow { path.append(.code(provider, flow)) }
        }
    }

    private func finish(_ account: Account) {
        accounts.added(account)
        done(account)
    }
}

enum AddAccountStep: Hashable {
    case setup(AccountProvider)
    case code(AccountProvider, SignInFlow)
}

private struct ProviderRow: View {
    let provider: AccountProvider

    var body: some View {
        HStack(spacing: Spacing.m) {
            AccountProviderIcon(provider: provider.id)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(provider.id == .other ? AccountsCopy.string("accounts.provider.other") : provider.name)
                    .font(.hub.rowTitle)
                Text(provider.services.map(AccountsCopy.service).joined(separator: " · "))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.tertiary)
                .accessibilityHidden(true)
        }
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

// MARK: What to use, and the sign-in

/// The services ticked before the sign-in, then the sign-in this provider takes on this hub.
struct AccountSetupView: View {
    let accounts: AccountsModel
    let provider: AccountProvider
    var address: String = ""
    let done: (Account) -> Void
    let code: (SignInFlow) -> Void

    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    @Environment(\.webAuthenticationSession) private var webAuthenticationSession
    @State private var mailOn = true
    @State private var mailWrite = false
    @State private var calendarOn = true
    @State private var calendarWrite = false
    @State private var contactsOn = true
    /// Google offers both: its own page for the calendars, or an app password for Gmail.
    @State private var withPassword = false
    @State private var form = PasswordFields()
    @State private var working = false
    @State private var error: APIError?
    @State private var failure: String?
    /// One key per attempt that reached the hub, so a retry never adds the account twice.
    @State private var key = UUID().uuidString.lowercased()

    private var usesPassword: Bool { provider.takesPassword && (withPassword || !(provider.signsInWithGoogle || provider.signsInWithCode)) }
    private var offered: [AccountService] { usesPassword ? provider.servicesWithPassword : provider.servicesWithSignIn }

    var body: some View {
        Form {
            Section {
                if offered.contains(.mail) {
                    Toggle(isOn: $mailOn) { Label(AccountsCopy.service(.mail), systemImage: "envelope") }
                    if mailOn {
                        Picker(AccountsCopy.string("accounts.access"), selection: $mailWrite) {
                            Text(AccountsCopy.string("accounts.access.read")).tag(false)
                            Text(AccountsCopy.string("accounts.mail.write")).tag(true)
                        }
                    }
                }
                if offered.contains(.calendar) {
                    Toggle(isOn: $calendarOn) { Label(AccountsCopy.service(.calendar), systemImage: "calendar") }
                    if calendarOn {
                        Picker(AccountsCopy.string("accounts.access"), selection: $calendarWrite) {
                            Text(AccountsCopy.string("accounts.access.read")).tag(false)
                            Text(AccountsCopy.string("accounts.calendar.write")).tag(true)
                        }
                    }
                }
                if offered.contains(.contacts) {
                    Toggle(isOn: $contactsOn) { Label(AccountsCopy.string("accounts.contacts.birthdays"), systemImage: "gift") }
                }
            } header: {
                Text(AccountsCopy.string("accounts.use"))
            } footer: {
                SettingsFooter(AccountsCopy.string("accounts.use.footer"))
            }
            .tint(Color.hub.tint)

            if let error {
                Section { AccountsErrorRow(error: error) { self.error = nil } }
            } else if let failure {
                Section { SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusPending, text: failure) }
            }

            if usesPassword {
                PasswordForm(provider: provider, fields: $form, help: provider.helpURL)
                Section {
                    Button {
                        Task { await addWithPassword() }
                    } label: {
                        working ? AnyView(ProgressView().frame(maxWidth: .infinity)) : AnyView(Text(AccountsCopy.string("accounts.password.add")).frame(maxWidth: .infinity))
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(Color.hub.tint)
                    .disabled(working || !form.isComplete(for: provider) || choices.isEmpty)
                    .listRowBackground(Color.clear)
                } footer: {
                    SettingsFooter(AccountsCopy.string("accounts.password.footer"))
                }
            } else {
                Section {
                    Button {
                        Task { await signIn() }
                    } label: {
                        Group {
                            if working {
                                ProgressView()
                            } else {
                                Text(
                                    provider.signsInWithCode
                                        ? AccountsCopy.string("accounts.sign_in.microsoft")
                                        : AccountsCopy.string("accounts.sign_in.google"))
                            }
                        }
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(Color.hub.tint)
                    .disabled(working || choices.isEmpty)
                    .listRowBackground(Color.clear)
                    if provider.takesPassword {
                        Button(AccountsCopy.string("accounts.sign_in.password_instead")) { withPassword = true }
                            .font(.hub.rowContext)
                    }
                } footer: {
                    SettingsFooter(
                        provider.signsInWithCode
                            ? AccountsCopy.string("accounts.sign_in.microsoft.footer") : AccountsCopy.string("accounts.sign_in.google.footer"))
                }
            }
        }
        .settingsForm()
        .navigationTitle(provider.id == .other ? AccountsCopy.string("accounts.provider.other") : provider.name)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .onAppear {
            if form.address.isEmpty { form.address = address }
            if form.imapHost.isEmpty, let imap = provider.imap { form.imapHost = imap.host }
        }
    }

    private var choices: AccountChoices {
        AccountChoices(
            mail: offered.contains(.mail) ? AccountServiceChoice(on: mailOn, access: mailWrite ? .write : .read) : nil,
            calendar: offered.contains(.calendar) ? AccountServiceChoice(on: calendarOn, access: calendarWrite ? .write : .read) : nil,
            contacts: offered.contains(.contacts) ? AccountServiceChoice(on: contactsOn) : nil)
    }

    private func addWithPassword() async {
        let sent = form.request(provider: provider, services: choices)
        // Sent once: the field is empty again whatever the hub answers.
        form.password = ""
        working = true
        defer { working = false }
        do throws(APIError) {
            let account = try await accounts.client.send(Routes.Accounts.add(sent, idempotencyKey: key)).account
            key = UUID().uuidString.lowercased()
            done(account)
        } catch {
            withAnimation { self.error = error; failure = nil }
        }
    }

    private func signIn() async {
        error = nil
        failure = nil
        working = true
        defer { working = false }
        if provider.signsInWithCode {
            do throws(APIError) {
                code(try await accounts.client.send(Routes.Accounts.startMicrosoft(choices)).flow)
            } catch {
                withAnimation { self.error = error }
            }
            return
        }
        guard let app = provider.oauth?.app, let scheme = app.callbackScheme else { return }
        let pkce = PKCE.make()
        let state = PKCE.state()
        let returned: String
        if model.mode.isMock {
            // The demo hub takes any code: Google's page is not opened.
            returned = "demo-code"
        } else {
            guard let url = GoogleSignIn.authorizeURL(app, choices: choices, pkce: pkce, state: state) else { return }
            do {
                let callback = try await webAuthenticationSession.authenticate(
                    using: url, callback: .customScheme(scheme), additionalHeaderFields: [:])
                returned = try GoogleSignIn.code(from: callback, state: state)
            } catch let refused as GoogleSignIn.CallbackError {
                if case .refused("access_denied") = refused { return }
                withAnimation { failure = AccountsCopy.string("accounts.sign_in.google.failed") }
                return
            } catch {
                // Closed by the user: nothing to say.
                return
            }
        }
        do throws(APIError) {
            let account = try await accounts.client.send(
                Routes.Accounts.addGoogle(
                    GoogleAppSignIn(code: returned, codeVerifier: pkce.verifier, redirectURI: app.redirectURI, services: choices),
                    idempotencyKey: key)
            ).account
            key = UUID().uuidString.lowercased()
            done(account)
        } catch {
            withAnimation { self.error = error }
        }
    }
}

/// What the password form holds until it is sent.
struct PasswordFields: Equatable {
    var address = ""
    var password = ""
    var username = ""
    var label = ""
    var imapHost = ""
    var imapPort = ""
    var smtpHost = ""
    var smtpPort = ""
    var caldavURL = ""
    var carddavURL = ""

    func isComplete(for provider: AccountProvider) -> Bool {
        let named = address.contains("@") || !username.trimmingCharacters(in: .whitespaces).isEmpty
        let host = !provider.fields.contains("imap") || !imapHost.trimmingCharacters(in: .whitespaces).isEmpty
        return named && !password.isEmpty && host
    }

    func request(provider: AccountProvider, services: AccountChoices) -> PasswordAccountForm {
        func text(_ value: String) -> String? {
            let trimmed = value.trimmingCharacters(in: .whitespaces)
            return trimmed.isEmpty ? nil : trimmed
        }
        let asks = Set(provider.fields)
        return PasswordAccountForm(
            provider: provider.rawID, address: address.trimmingCharacters(in: .whitespaces), password: password,
            username: text(username), label: text(label),
            imap: asks.contains("imap") ? text(imapHost).map { AccountHost(host: $0, port: Int(imapPort)) } : nil,
            smtp: asks.contains("smtp") ? text(smtpHost).map { AccountHost(host: $0, port: Int(smtpPort)) } : nil,
            caldavURL: asks.contains("caldav_url") ? text(caldavURL) : nil,
            carddavURL: asks.contains("carddav_url") ? text(carddavURL) : nil,
            services: services)
    }
}

/// The address, the app password and, for another host, its servers.
private struct PasswordForm: View {
    let provider: AccountProvider
    @Binding var fields: PasswordFields
    let help: URL?

    var body: some View {
        Section {
            TextField(AccountsCopy.string("accounts.password.address"), text: $fields.address)
                .textContentType(.username)
                #if os(iOS)
                .keyboardType(.emailAddress)
                .textInputAutocapitalization(.never)
                #endif
                .autocorrectionDisabled()
            SecureField(AccountsCopy.string("accounts.password.password"), text: $fields.password)
                .textContentType(.password)
            if let help {
                Link(destination: help) {
                    Label(AccountsCopy.string("accounts.password.help \(provider.name)"), systemImage: "questionmark.circle")
                }
                .font(.hub.rowContext)
            }
        } header: {
            Text(AccountsCopy.string("accounts.password.title"))
        } footer: {
            SettingsFooter(AccountsCopy.string("accounts.password.app_password"))
        }

        if provider.fields.contains("imap") {
            Section {
                TextField(AccountsCopy.string("accounts.host.imap"), text: $fields.imapHost).hostField()
                TextField(AccountsCopy.string("accounts.host.port"), text: $fields.imapPort).portField()
                TextField(AccountsCopy.string("accounts.host.smtp"), text: $fields.smtpHost).hostField()
                TextField(AccountsCopy.string("accounts.host.port"), text: $fields.smtpPort).portField()
            } header: {
                Text(AccountsCopy.string("accounts.host.title"))
            } footer: {
                SettingsFooter(AccountsCopy.string("accounts.host.footer"))
            }
        }
        if provider.fields.contains("caldav_url") || provider.fields.contains("carddav_url") {
            Section {
                if provider.fields.contains("caldav_url") {
                    TextField(AccountsCopy.string("accounts.host.caldav"), text: $fields.caldavURL).hostField()
                }
                if provider.fields.contains("carddav_url") {
                    TextField(AccountsCopy.string("accounts.host.carddav"), text: $fields.carddavURL).hostField()
                }
            } footer: {
                SettingsFooter(AccountsCopy.string("accounts.host.dav.footer"))
            }
        }
        Section {
            TextField(AccountsCopy.string("accounts.password.username"), text: $fields.username).hostField()
            TextField(AccountsCopy.string("accounts.password.label"), text: $fields.label)
        } footer: {
            SettingsFooter(AccountsCopy.string("accounts.password.optional.footer"))
        }
    }
}

extension View {
    fileprivate func hostField() -> some View {
        self
            #if os(iOS)
            .keyboardType(.URL)
            .textInputAutocapitalization(.never)
            #endif
            .autocorrectionDisabled()
    }

    fileprivate func portField() -> some View {
        self
            #if os(iOS)
            .keyboardType(.numberPad)
            #endif
    }
}

// MARK: Microsoft's code

/// The code to type on Microsoft's page, which the hub waits for: read again every `interval`
/// seconds until the account is there, the code expired or the sign-in was refused.
struct DeviceCodeView: View {
    let accounts: AccountsModel
    let provider: AccountProvider
    @State var flow: SignInFlow
    let done: (Account) -> Void
    let back: () -> Void

    @Environment(\.openURL) private var openURL
    @State private var copied = false
    @State private var error: APIError?

    var body: some View {
        Form {
            Section {
                VStack(spacing: Spacing.m) {
                    Text(AccountsCopy.string("accounts.code.instructions"))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(flow.userCode ?? "—")
                        .font(.system(.largeTitle, design: .monospaced).weight(.bold))
                        .kerning(2)
                        .textSelection(.enabled)
                        .accessibilityLabel(AccountsCopy.string("accounts.code.label \(spelled)"))
                    HStack(spacing: Spacing.m) {
                        Button(copied ? AccountsCopy.string("accounts.code.copied") : AccountsCopy.string("accounts.code.copy"),
                            systemImage: copied ? "checkmark" : "doc.on.doc"
                        ) {
                            SettingsAppInfo.copyToPasteboard(flow.userCode ?? "")
                            withAnimation { copied = true }
                        }
                        .buttonStyle(.bordered)
                        if let page = flow.verificationURI {
                            Button(AccountsCopy.string("accounts.code.open"), systemImage: "safari") { openURL(page) }
                                .buttonStyle(.borderedProminent)
                                .tint(Color.hub.tint)
                        }
                    }
                    .font(.hub.rowContext.weight(.semibold))
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, Spacing.s)
            } footer: {
                if let page = flow.verificationURI {
                    SettingsFooter(AccountsCopy.string("accounts.code.footer \(page.host() ?? page.absoluteString)"))
                }
            }

            Section {
                switch flow.status {
                case .waiting:
                    HStack(spacing: Spacing.m) {
                        ProgressView()
                        Text(waitingLine)
                            .font(.hub.rowContext)
                            .foregroundStyle(.secondary)
                    }
                case .done:
                    Label(AccountsCopy.string("accounts.code.done"), systemImage: "checkmark.circle.fill")
                        .foregroundStyle(Color.hub.statusOk)
                default:
                    SettingsNotice(
                        symbol: "exclamationmark.circle.fill", tone: .hub.statusPending, text: flow.error ?? AccountsCopy.flowEnded(flow.status))
                    Button(AccountsCopy.string("accounts.code.again")) { back() }
                }
                if let error {
                    AccountsErrorRow(error: error) { self.error = nil }
                }
            }
        }
        .settingsForm()
        .navigationTitle(provider.name)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .task(id: flow.id) { await follow() }
        .onDisappear {
            guard flow.status == .waiting else { return }
            let id = flow.id
            let client = accounts.client
            Task { _ = try? await client.send(Routes.Accounts.cancelFlow(id)) }
        }
    }

    private var spelled: String { (flow.userCode ?? "").map(String.init).joined(separator: " ") }

    private var waitingLine: String {
        guard let expires = flow.expiresAt else { return AccountsCopy.string("accounts.code.waiting") }
        let time = expires.formatted(.dateTime.hour().minute().locale(.hub))
        return AccountsCopy.string("accounts.code.waiting.until \(time)")
    }

    private func follow() async {
        while flow.status == .waiting, !Task.isCancelled {
            try? await Task.sleep(for: .seconds(flow.interval))
            if Task.isCancelled { return }
            do throws(APIError) {
                flow = try await accounts.client.send(Routes.Accounts.flow(flow.id)).flow
                error = nil
            } catch {
                if case .notFound = error {
                    flow.status = .expired
                } else if !error.isConnectivity {
                    self.error = error
                }
            }
        }
        if flow.status == .done, let account = flow.account { done(account) }
    }
}
