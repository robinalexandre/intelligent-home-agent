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
    let done: (_ filled: Bool) -> Void

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var username = ""
    @State private var password = ""
    @State private var working = false
    @State private var problem: String?
    @FocusState private var focused: Field?

    private enum Field: Hashable { case username, password }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        Label {
                            Text(BrowserCopy.string("browser.fill.signing_in \(field.shownSite)"))
                                .font(.hub.cardTitle)
                        } icon: {
                            Image(systemName: "lock.fill").foregroundStyle(Color.hub.tint)
                        }
                        .accessibilityIdentifier("fill.site")
                        if let origin = field.origin {
                            Text(BrowserCopy.string("browser.fill.origin \(origin)"))
                                .font(.hub.ref(.footnote))
                                .foregroundStyle(.secondary)
                                .textSelection(.enabled)
                                .accessibilityIdentifier("fill.origin")
                        }
                    }
                    .padding(.vertical, Spacing.xxs)
                }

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
                    SettingsFooter(BrowserCopy.string("browser.fill.autofill \(field.shownSite)"))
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

                if let problem {
                    Section {
                        Label(problem, systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(Color.hub.statusAttentionText)
                            .accessibilityIdentifier("fill.problem")
                    }
                }
            }
            .formStyle(.grouped)
            .navigationTitle(BrowserCopy.string("browser.fill"))
            #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.cancel) { close(filled: false) }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(BrowserCopy.string("browser.fill.button")) { Task { await fill() } }
                        .disabled(!sendable || working)
                        .accessibilityIdentifier("fill.send")
                }
            }
        }
        #if os(macOS)
            .frame(minWidth: 440, idealWidth: 480, minHeight: 380, idealHeight: 440)
        #endif
        .interactiveDismissDisabled(working)
        .onAppear { focused = field.field == .password && field.vaults.isEmpty ? .password : .username }
        .onDisappear(perform: wipe)
    }

    private var sendable: Bool {
        guard field.origin != nil else { return false }
        return PasswordFill(origin: field.origin ?? "", username: username, password: password).isSendable
    }

    private func fill() async {
        guard sendable, !working, let origin = field.origin else { return }
        let request = PasswordFill(origin: origin, username: username, password: password)
        // The only copy left is the request's, gone once it is sent.
        wipe()
        working = true
        defer { working = false }
        do {
            _ = try await model.repository.client.send(Routes.Browser.fill(request))
            close(filled: true)
        } catch {
            problem = BrowserCopy.message(for: error)
        }
    }

    private func fillFromVault(_ vault: String) async {
        guard !working, let origin = field.origin else { return }
        wipe()
        working = true
        defer { working = false }
        do {
            _ = try await model.repository.client.send(Routes.Browser.vaultFill(origin: origin))
            close(filled: true)
        } catch {
            problem = BrowserCopy.message(for: error, vault: vault)
        }
    }

    private func wipe() {
        username = ""
        password = ""
    }

    private func close(filled: Bool) {
        wipe()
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

    static func check(_ model: AppModel) async -> Outcome {
        do {
            let field = try await model.repository.client.send(Routes.Browser.loginField())
            if field.canFill { return .sheet(field) }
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
