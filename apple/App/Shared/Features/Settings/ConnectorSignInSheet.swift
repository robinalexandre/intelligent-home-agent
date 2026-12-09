import AuthenticationServices
import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// What the connectors' sheet may do besides its fields (hub-api.md §2.10): sign a service in,
/// disconnect one. Set by the Configure sheet of `connectors` on a hub of level 7; the snapshots
/// draw the form without it.
struct ConnectorActions {
    /// Nil where this build cannot catch the service's answer (a link host of the hub's own):
    /// the row says where to sign in instead.
    var signIn: (() -> Void)?
    var disconnect: (_ name: String, _ label: String) -> Void
}

extension EnvironmentValues {
    @Entry var connectorActions: ConnectorActions?
}

/// A connector signed in: who, and Disconnect (asked first). Its tokens stay on the server.
struct SignedInConnectorRow: View {
    let title: String
    let name: String
    let url: String?
    let signedIn: ConnectorSignedIn
    let actions: ConnectorActions?

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(title)
                Label(
                    signedIn.account.map { SettingsCopy.string("settings.connectors.connected_as \($0)") }
                        ?? SettingsCopy.string("settings.connectors.connected"),
                    systemImage: "checkmark.circle.fill"
                )
                .font(.hub.footnote)
                .foregroundStyle(Color.hub.statusOkText)
                .accessibilityIdentifier("connector.signed_in.\(name)")
                if let url { Text(url).font(.hub.footnote).foregroundStyle(.secondary) }
            }
            Spacer()
            if let actions {
                Button(SettingsCopy.string("settings.connectors.disconnect"), role: .destructive) {
                    actions.disconnect(name, title)
                }
                .buttonStyle(.borderless)
                .font(.hub.footnote.weight(.semibold))
                .accessibilityIdentifier("connector.disconnect.\(name)")
            }
        }
    }
}

/// Se connecter à un service: what the user knows of it, then the service's own login page in
/// `ASWebAuthenticationSession`. The server finds the login, registers itself and keeps the
/// tokens; the app only checks the state it saw and hands the code to the server, in a body.
struct ConnectorSignInSheet: View {
    let done: (ConnectorSignInCompleted) -> Void

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.webAuthenticationSession) private var webAuthenticationSession
    @State private var label = ""
    @State private var name = ""
    @State private var nameEdited = false
    @State private var url = ""
    @State private var scope = ""
    @State private var clientID = ""
    @State private var writes = "off"
    @State private var working = false
    @State private var error: APIError?
    @State private var failure: String?

    private var ready: Bool {
        ConnectorSignIn.isValidName(name) && url.trimmingCharacters(in: .whitespaces).hasPrefix("https://")
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(SettingsCopy.string("settings.connectors.form.label"), text: $label, prompt: Text("Qonto"))
                        .accessibilityIdentifier("connector.form.label")
                        .onChange(of: label) { if !nameEdited { name = ConnectorSignIn.suggestedName(for: label) } }
                    TextField(
                        SettingsCopy.string("settings.connectors.form.name"),
                        text: Binding(get: { name }, set: { name = $0; nameEdited = true }), prompt: Text("bank")
                    )
                    .accessibilityIdentifier("connector.form.name")
                    TextField(
                        SettingsCopy.string("settings.connectors.form.url"), text: $url,
                        prompt: Text(verbatim: "https://mcp.example.com/mcp")
                    )
                    .accessibilityIdentifier("connector.form.url")
                    #if os(iOS)
                        .keyboardType(.URL)
                    #endif
                    Picker(SettingsCopy.string("settings.connectors.form.writes"), selection: $writes) {
                        Text(SettingsCopy.string("settings.connectors.form.writes.off")).tag("off")
                        Text(SettingsCopy.string("settings.connectors.form.writes.confirm")).tag("confirm")
                    }
                }
                .autocorrectionDisabled()
                #if os(iOS)
                    .textInputAutocapitalization(.never)
                #endif

                Section {
                    TextField(SettingsCopy.string("settings.connectors.form.scope"), text: $scope, prompt: Text(verbatim: "offline_access"))
                        .autocorrectionDisabled()
                        #if os(iOS)
                            .textInputAutocapitalization(.never)
                        #endif
                } footer: {
                    SettingsFooter(SettingsCopy.string("settings.connectors.form.scope.footer"))
                }
                Section {
                    TextField(SettingsCopy.string("settings.connectors.form.client_id"), text: $clientID)
                        .autocorrectionDisabled()
                        #if os(iOS)
                            .textInputAutocapitalization(.never)
                        #endif
                } footer: {
                    SettingsFooter(SettingsCopy.string("settings.connectors.form.client_id.footer"))
                }

                if let error {
                    Section {
                        Label(FeatureConfigureSheet.message(for: error), systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(Color.hub.statusAttentionText)
                            .accessibilityIdentifier("connector.form.error")
                    }
                } else if let failure {
                    Section { SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusPending, text: failure) }
                }

                Section {
                    Button {
                        Task { await signIn() }
                    } label: {
                        Group {
                            if working { ProgressView() } else { Text(SettingsCopy.string("settings.connectors.form.go")) }
                        }
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(Color.hub.tint)
                    .disabled(working || !ready)
                    .listRowBackground(Color.clear)
                    .accessibilityIdentifier("connector.form.go")
                } footer: {
                    SettingsFooter(SettingsCopy.string("settings.connectors.form.footer"))
                }
            }
            .formStyle(.grouped)
            .navigationTitle(SettingsCopy.string("settings.connectors.form.title"))
            #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.cancel) { dismiss() }
                }
            }
        }
        #if os(macOS)
            .frame(minWidth: 460, idealWidth: 500, minHeight: 520)
        #endif
    }

    private func signIn() async {
        error = nil
        failure = nil
        guard let redirect = ConnectorSignIn.redirectURI(linkHost: DeepLink.linkHost, pairedHost: model.pairing.host ?? "hub.example.com"),
            let callbackHost = redirect.host()
        else {
            failure = SettingsCopy.string("settings.connectors.web_only")
            return
        }
        working = true
        defer { working = false }
        let client = model.repository.client
        let start = ConnectorSignInStart(
            name: name, url: url, label: label, scope: scope, clientID: clientID, writes: writes, redirectURI: redirect.absoluteString)
        let started: ConnectorSignInStarted.Started
        do {
            started = try await client.send(Routes.Connectors.startSignIn(start)).signIn
        } catch {
            withAnimation { self.error = error }
            return
        }
        guard let page = URL(string: started.authorizeURL), page.scheme == "https", let state = ConnectorSignIn.state(of: page) else {
            failure = SettingsCopy.string("settings.connectors.wrong_state")
            return
        }
        let completion: ConnectorSignInCompletion
        if model.mode.isMock {
            // The demo's service takes any code: its page is not opened.
            completion = ConnectorSignInCompletion(state: state, code: "demo-code")
        } else {
            do {
                let callback = try await webAuthenticationSession.authenticate(
                    using: page, callback: .https(host: callbackHost, path: redirect.path()),
                    preferredBrowserSession: .ephemeral, additionalHeaderFields: [:])
                completion = try ConnectorSignIn.completion(from: callback, redirectURI: redirect, state: state)
            } catch is ConnectorSignIn.CallbackError {
                withAnimation { failure = SettingsCopy.string("settings.connectors.wrong_state") }
                return
            } catch {
                // Closed by the user: nothing to say, nothing sent.
                return
            }
        }
        do {
            let completed = try await client.send(Routes.Connectors.completeSignIn(completion))
            if completed.signIn.status == .connected {
                done(completed)
                dismiss()
            } else {
                withAnimation { failure = SettingsCopy.string("settings.connectors.declined") }
            }
        } catch {
            withAnimation { self.error = error }
        }
    }
}
