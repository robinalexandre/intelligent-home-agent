import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// "Fill from my passwords": two native fields AutoFill fills from Apple Passwords, 1Password,
/// Bitwarden or any AutoFill provider, behind Face ID or Touch ID, for the site the remote
/// browser shows. The values go once to the hub, bound to the origin shown here; the hub types
/// them only if the page is still on that origin, never into a frame. Nothing is kept: the fields
/// are emptied as soon as the request is built, whatever comes of it, and when the sheet closes.
///
/// iOS and macOS have no way to hand AutoFill a site chosen at runtime (it suggests by the app's
/// own associated domains), so the site is shown large and the footnote points to the key above
/// the keyboard, which searches every saved login.
struct PasswordFillSheet: View {
    /// The field as the hub saw it when the sheet opened: its origin is what the fill is bound to.
    let field: LoginField
    /// Opened from the chat's fill link (`hub://fill`): the tab the assistant asked the login
    /// on, the email and password steps both filled, then the form sent.
    var fromChat = false
    /// What the hub answered a fill, and whether a password was sent with it.
    var onAnswer: ((_ answer: FillAnswer, _ passwordSent: Bool) -> Void)?
    /// Cancelled on the code step, from the chat: the site is waiting for a code (its name).
    var onWaitingCode: ((_ site: String) -> Void)?
    let done: (_ filled: Bool) -> Void

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var username = ""
    @State private var password = ""
    @State private var code = ""
    @State private var working = false
    @State private var problem: String?
    @State private var step: Step?
    /// The page the code is for: the one the last answer showed, not the one the sheet opened on.
    @State private var codeField: LoginField?
    /// The fill being checked for a code step: leaving the check does not undo it.
    @State private var checked: (answer: FillAnswer, passwordSent: Bool)?
    @State private var closed = false
    @FocusState private var focused: Field?

    private enum Field: Hashable { case username, password, code }
    private enum Step { case login, checking, code }

    /// How long the sheet looks for a code field after a fill, and after a code was sent.
    private static let polls = 8
    private static let pause = Duration.seconds(1)
    private static let afterSend = Duration.seconds(3)

    private var currentStep: Step { step ?? (field.canEnterCode ? .code : .login) }
    private var shown: LoginField { currentStep == .login ? field : (codeField ?? field) }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        Label {
                            Text(BrowserCopy.string("browser.fill.signing_in \(shown.shownSite)"))
                                .font(.hub.cardTitle)
                        } icon: {
                            Image(systemName: "lock.fill").foregroundStyle(Color.hub.tint)
                        }
                        .accessibilityIdentifier("fill.site")
                        if let origin = shown.origin {
                            Text(BrowserCopy.string("browser.fill.origin \(origin)"))
                                .font(.hub.ref(.footnote))
                                .foregroundStyle(.secondary)
                                .textSelection(.enabled)
                                .accessibilityIdentifier("fill.origin")
                        }
                    }
                    .padding(.vertical, Spacing.xxs)
                }

                switch currentStep {
                case .login: loginSections
                case .checking:
                    Section {
                        HStack(spacing: Spacing.s) {
                            ProgressView()
                            Text(BrowserCopy.string("browser.fill.checking"))
                        }
                        .accessibilityIdentifier("fill.checking")
                    }
                case .code:
                    Section {
                        TextField(BrowserCopy.string("browser.fill.code.label"), text: $code)
                            .textContentType(.oneTimeCode)
                            .autocorrectionDisabled()
                            .focused($focused, equals: .code)
                            .submitLabel(.done)
                            .onSubmit { Task { await sendCode() } }
                            #if os(iOS)
                                .keyboardType(.numbersAndPunctuation)
                                .textInputAutocapitalization(.never)
                            #endif
                            .privacySensitive()
                            .accessibilityIdentifier("fill.code")
                    } footer: {
                        SettingsFooter(BrowserCopy.string("browser.fill.code.footer"))
                    }
                }

                if let problem {
                    Section {
                        Label(problem, systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(Color.hub.statusAttentionText)
                            .accessibilityIdentifier("fill.problem")
                    }
                }
            }
            .formStyle(.grouped)
            .navigationTitle(BrowserCopy.string(currentStep == .code ? "browser.fill.code.title" : "browser.fill"))
            #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.cancel) { close(filled: false) }
                }
                switch currentStep {
                case .login:
                    ToolbarItem(placement: .confirmationAction) {
                        Button(BrowserCopy.string("browser.fill.button")) { Task { await fill() } }
                            .disabled(!sendable || working)
                            .accessibilityIdentifier("fill.send")
                    }
                case .code:
                    ToolbarItem(placement: .confirmationAction) {
                        Button(BrowserCopy.string("browser.fill.code.send")) { Task { await sendCode() } }
                            .disabled(!codeSendable || working)
                            .accessibilityIdentifier("fill.code.send")
                    }
                case .checking:
                    ToolbarItem(placement: .confirmationAction) { EmptyView() }
                }
            }
        }
        #if os(macOS)
            .frame(minWidth: 440, idealWidth: 480, minHeight: 380, idealHeight: 440)
        #endif
        .interactiveDismissDisabled(working)
        .onAppear {
            if currentStep == .code { focused = .code } else {
                focused = field.field == .password && field.vaults.isEmpty ? .password : .username
            }
        }
        .onDisappear {
            if !closed { sayLeft() }
            closed = true
            wipe()
        }
    }

    @ViewBuilder
    private var loginSections: some View {
        Group {
                Section {
                    TextField(BrowserCopy.string("browser.fill.username"), text: $username)
                        .textContentType(.username)
                        .autocorrectionDisabled()
                        .focused($focused, equals: .username)
                        .submitLabel(.next)
                        .onSubmit { focused = .password }
                        #if os(iOS)
                            .keyboardType(.emailAddress)
                            .textInputAutocapitalization(.never)
                        #endif
                        .privacySensitive()
                        .accessibilityIdentifier("fill.username")
                    SecureField(BrowserCopy.string("browser.fill.password"), text: $password)
                        .textContentType(.password)
                        .focused($focused, equals: .password)
                        .submitLabel(.done)
                        .onSubmit { Task { await fill() } }
                        .privacySensitive()
                        .accessibilityIdentifier("fill.password")
                } footer: {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        SettingsFooter(BrowserCopy.string("browser.fill.autofill \(field.shownSite)"))
                        if fromChat { SettingsFooter(BrowserCopy.string("browser.fill.chat.footer")) }
                    }
                }

                if !field.vaults.isEmpty {
                    Section {
                        ForEach(field.vaults, id: \.self) { vault in
                            Button {
                                Task { await fillFromVault(vault) }
                            } label: {
                                Label(BrowserCopy.string("browser.fill.vault \(PasswordVault.name(vault))"), systemImage: "lock.shield")
                            }
                            .disabled(working)
                            .accessibilityIdentifier("fill.vault.\(vault)")
                        }
                    } footer: {
                        SettingsFooter(BrowserCopy.string("browser.fill.vault.footer"))
                    }
                }
        }
    }

    private var sendable: Bool {
        guard field.origin != nil else { return false }
        return PasswordFill(origin: field.origin ?? "", username: username, password: password).isSendable
    }

    private var codeSendable: Bool {
        guard let origin = shown.origin else { return false }
        let request = PasswordFill(origin: origin, username: nil, password: nil, code: code)
        return request.code != nil && request.isSendable
    }

    private func fill() async {
        guard sendable, !working, let origin = field.origin else { return }
        let request = PasswordFill(origin: origin, username: username, password: password, fromChat: fromChat)
        let passwordSent = request.password != nil
        // The only copy left is the request's, gone once it is sent.
        wipe()
        working = true
        defer { working = false }
        do {
            let answer = try await model.repository.client.send(Routes.Browser.fill(request))
            await answered(answer, passwordSent: passwordSent)
        } catch {
            problem = BrowserCopy.message(for: error)
        }
    }

    private func answered(_ answer: FillAnswer, passwordSent: Bool) async {
        if fromChat, answer.codeStep, answer.filled.contains("password") {
            working = false
            await watchForCode(answer, passwordSent: passwordSent)
        } else {
            onAnswer?(answer, passwordSent)
            close(filled: true)
        }
    }

    /// After the password went in from the chat: the site may ask a code on the next screen.
    private func watchForCode(_ answer: FillAnswer, passwordSent: Bool) async {
        checked = (answer, passwordSent)
        step = .checking
        for _ in 0..<Self.polls {
            try? await Task.sleep(for: Self.pause)
            if closed || Task.isCancelled { return }
            if let found = await codeShowing() {
                if closed { return }
                codeField = found
                step = .code
                focused = .code
                return
            }
        }
        if closed { return }
        onAnswer?(answer, passwordSent)
        close(filled: true)
    }

    /// The page as the hub sees it now, when it asks a code (never clicks its way in).
    private func codeShowing() async -> LoginField? {
        guard let found = try? await model.repository.client.send(Routes.Browser.loginField(fromChat: fromChat, expectCode: true)),
            found.canEnterCode
        else { return nil }
        return found
    }

    private func sendCode() async {
        guard codeSendable, !working, let origin = shown.origin else { return }
        let request = PasswordFill(origin: origin, username: nil, password: nil, fromChat: fromChat, code: code)
        wipe()
        working = true
        problem = nil
        defer { working = false }
        do {
            let answer = try await model.repository.client.send(Routes.Browser.fill(request))
            try? await Task.sleep(for: Self.afterSend)
            if closed { return }
            if await codeShowing() != nil {
                problem = BrowserCopy.string("browser.fill.code.still")
                focused = .code
            } else {
                onAnswer?(answer, false)
                close(filled: true)
            }
        } catch {
            problem = error.fillRefusal == .noField
                ? BrowserCopy.string("browser.fill.code.missing") : BrowserCopy.message(for: error)
        }
    }

    private func fillFromVault(_ vault: String) async {
        guard !working, let origin = field.origin else { return }
        wipe()
        working = true
        defer { working = false }
        do {
            let answer = try await model.repository.client.send(Routes.Browser.vaultFill(origin: origin, fromChat: fromChat))
            await answered(answer, passwordSent: true)
        } catch {
            problem = BrowserCopy.message(for: error, vault: vault)
        }
    }

    private func wipe() {
        username = ""
        password = ""
        code = ""
    }

    /// Left before the end: the password already went in, and the site may wait for a code.
    private func sayLeft() {
        if currentStep == .checking, let checked {
            onAnswer?(checked.answer, checked.passwordSent)
        } else if fromChat, currentStep == .code {
            onWaitingCode?(shown.shownSite)
        }
    }

    private func close(filled: Bool) {
        wipe()
        if !filled { sayLeft() }
        closed = true
        if filled { model.toasts.show(ToastItem(BrowserCopy.string("browser.fill.done"), symbol: "checkmark.circle.fill")) }
        done(filled)
        dismiss()
    }
}

/// What opens the sheet: asks the hub which field has the focus, then shows the sheet, or says
/// why it cannot (no field focused, a frame, no browser).
@MainActor
enum PasswordFillStart {
    enum Outcome {
        case sheet(LoginField)
        case message(String)
    }

    /// `fromChat`: the chat's fill link, for the tab the assistant asked the login on.
    static func check(_ model: AppModel, fromChat: Bool = false) async -> Outcome {
        do {
            let field = try await model.repository.client.send(Routes.Browser.loginField(fromChat: fromChat))
            if field.canFill || field.canEnterCode { return .sheet(field) }
            return .message(BrowserCopy.string(field.inFrame ? "browser.fill.in_frame" : "browser.fill.no_field"))
        } catch {
            return .message(BrowserCopy.message(for: error))
        }
    }
}

/// A field the sheet was opened for, as a sheet's item.
struct FillRequestItem: Identifiable {
    let field: LoginField
    let id = UUID()
}

/// `hub://fill`, the link the hub writes under a reply that needs the user's login: the fill
/// sheet right over the chat, for the tab the assistant opened the login on, without opening
/// the browser. Once filled, the chat says so to the assistant, which goes on with the site.
struct ChatFillSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(ChatStore.self) private var chat
    @Environment(\.dismiss) private var dismiss
    @State private var field: LoginField?

    var body: some View {
        if let field {
            PasswordFillSheet(field: field, fromChat: true, onAnswer: { answer, passwordSent in
                let site = field.shownSite
                let key: String.LocalizationValue = passwordSent && !answer.filled.contains("password")
                    ? "browser.fill.chat.email_only \(site)" : "browser.fill.chat.done \(site)"
                let text = BrowserCopy.string(key)
                Task { _ = await chat.send(text: text, attachments: []) }
            }, onWaitingCode: { site in
                let text = BrowserCopy.string("browser.fill.chat.waiting_code \(site)")
                Task { _ = await chat.send(text: text, attachments: []) }
            }) { _ in }
        } else {
            ProgressView()
                .controlSize(.large)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .task { await start() }
        }
    }

    private func start() async {
        switch await PasswordFillStart.check(model, fromChat: true) {
        case .sheet(let found): field = found
        case .message(let text):
            model.toasts.show(ToastItem(text, symbol: "key"))
            dismiss()
        }
    }
}
