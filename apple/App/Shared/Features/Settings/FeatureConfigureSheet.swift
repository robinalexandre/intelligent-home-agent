import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Configurer: a feature's settings as the hub describes them (hub-api.md §2.8). What it needs
/// in one line, then its fields: a secret shows only whether it is set, with Replace and Remove;
/// a list adds and removes its items; a sign-in made elsewhere opens that screen. Save sends only
/// what changed, then turns the feature on when its switch opened the sheet.
struct FeatureConfigureSheet: View {
    let feature: FeatureState
    /// Opened from the row's switch: saved, the feature is turned on too.
    let turnOnAfterSave: Bool
    let openAccounts: () -> Void
    let done: (FeatureState?) -> Void

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var draft: SheetDraft?
    @State private var loadError: APIError?
    @State private var serverError: APIError?
    @State private var showProblems = false
    @State private var replacing: Set<String> = []
    @State private var working = false
    @State private var testing = false
    @State private var tested: FeatureTestResult?
    @State private var signingIn = false
    @State private var disconnecting: Disconnecting?

    /// A connector to disconnect, asked first.
    struct Disconnecting: Identifiable {
        let name: String
        let label: String
        var id: String { name }
    }

    /// The connectors' sign-in and Disconnect, on a hub that has them (API level 7).
    private var connectorActions: ConnectorActions? {
        guard feature.name == "connectors", model.capabilities.about?.asksComputers == true else { return nil }
        let link = ConnectorSignIn.redirectURI(linkHost: DeepLink.linkHost, pairedHost: model.pairing.host ?? "hub.example.com")
        return ConnectorActions(
            signIn: link == nil ? nil : { signingIn = true },
            disconnect: { name, label in disconnecting = Disconnecting(name: name, label: label) })
    }

    var body: some View {
        NavigationStack {
            Form {
                if let draft {
                    FeatureSheetForm(
                        draft: binding(draft), showProblems: showProblems, serverError: serverError,
                        replacing: $replacing, openAccounts: { dismiss(); openAccounts() })
                    if draft.sheet.test { testSection(draft) }
                    if let general = generalError {
                        Section { Label(general, systemImage: "exclamationmark.triangle.fill").foregroundStyle(Color.hub.statusAttentionText) }
                    }
                } else if let loadError {
                    Section { SettingsErrorRow(error: loadError) { Task { await load() } } }
                } else {
                    Section { ProgressView().frame(maxWidth: .infinity) }
                }
            }
            .formStyle(.grouped)
            .environment(\.connectorActions, connectorActions)
            .navigationTitle(feature.label)
            #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
            #endif
            .sheet(isPresented: $signingIn) {
                ConnectorSignInSheet { completed in
                    draft = SheetDraft(sheet: completed.settings)
                    serverError = nil
                    model.toasts.show(ToastItem(
                        SettingsCopy.string("settings.connectors.signed_in \(completed.signIn.name)"), symbol: "checkmark.circle.fill"))
                }
            }
            .confirmationDialog(
                SettingsCopy.string("settings.connectors.disconnect.confirm \(disconnecting?.label ?? "")"),
                isPresented: Binding(get: { disconnecting != nil }, set: { if !$0 { disconnecting = nil } }),
                titleVisibility: .visible, presenting: disconnecting
            ) { item in
                Button(SettingsCopy.string("settings.connectors.disconnect"), role: .destructive) {
                    Task { await disconnect(item.name) }
                }
                Button(CommonCopy.cancel, role: .cancel) {}
            } message: { _ in
                Text(SettingsCopy.string("settings.connectors.disconnect.message"))
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.cancel) { done(nil); dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(SettingsCopy.string("settings.configure.save")) { Task { await save() } }
                        .disabled(!(draft?.hasChanges ?? false) || working)
                        .accessibilityIdentifier("configure.save")
                }
            }
        }
        #if os(macOS)
            .frame(minWidth: 480, idealWidth: 520, minHeight: 440, idealHeight: 560)
        #endif
        .task { await load() }
    }

    /// An error that names no field of the sheet, said under it.
    private var generalError: String? {
        guard let serverError else { return nil }
        if case .invalid(let field?, _) = serverError, draft?.sheet.fields.contains(where: { $0.key == field }) == true { return nil }
        return Self.message(for: serverError)
    }

    static func message(for error: APIError) -> String {
        switch error {
        case .invalid(_, let detail) where !detail.isEmpty: detail
        case .server(_, _, let detail?) where !detail.isEmpty: detail
        case .badRequest(let detail) where !detail.isEmpty: detail
        default: FeatureSwitching.message(for: error)
        }
    }

    private func binding(_ initial: SheetDraft) -> Binding<SheetDraft> {
        Binding(get: { draft ?? initial }, set: { draft = $0; tested = nil })
    }

    @ViewBuilder private func testSection(_ draft: SheetDraft) -> some View {
        Section {
            Button {
                Task { await test() }
            } label: {
                HStack {
                    Label(SettingsCopy.string("settings.configure.test"), systemImage: "bolt.horizontal.circle")
                    if testing {
                        Spacer()
                        ProgressView().controlSize(.small)
                    }
                }
            }
            .disabled(testing || working)
            .accessibilityIdentifier("configure.test")
        } footer: {
            if let tested {
                Label(tested.message, systemImage: tested.ok ? "checkmark.circle.fill" : "xmark.octagon.fill")
                    .font(.hub.footnote)
                    .foregroundStyle(tested.ok ? Color.hub.statusOkText : Color.hub.statusAttentionText)
                    .accessibilityIdentifier("configure.test.result")
            }
        }
    }

    private func load() async {
        do {
            draft = SheetDraft(sheet: try await model.repository.client.send(Routes.Features.settings(feature.name)).settings)
            loadError = nil
        } catch {
            loadError = error
        }
    }

    private func test() async {
        guard let draft else { return }
        testing = true
        defer { testing = false }
        do {
            tested = try await model.repository.client.send(Routes.Features.test(feature.name, values: draft.change.values))
            serverError = nil
        } catch {
            serverError = error
            openReplace(for: error)
        }
    }

    private func save() async {
        guard let current = draft else { return }
        guard current.problems.isEmpty else {
            showProblems = true
            replacing.formUnion(current.secretsToRetype)
            return
        }
        working = true
        defer { working = false }
        do {
            let saved = try await model.repository.client.send(Routes.Features.saveSettings(feature.name, current.change))
            draft?.saved(as: saved.settings)
            serverError = nil
            var after = saved.feature
            if turnOnAfterSave && !after.on {
                after = (try? await FeatureSwitching.turn(feature.name, on: true, model: model)) ?? after
            } else {
                await model.capabilities.refresh(using: model.repository.client)
            }
            let key: String.LocalizationValue =
                saved.settings.applies == .live && !after.restartNeeded ? "settings.configure.saved" : "settings.configure.saved_restart"
            model.toasts.show(ToastItem(SettingsCopy.string(key), symbol: "checkmark.circle.fill"))
            done(after)
            dismiss()
        } catch {
            serverError = error
            showProblems = true
            openReplace(for: error)
        }
    }

    private func disconnect(_ name: String) async {
        working = true
        defer { working = false }
        do {
            let answer = try await model.repository.client.send(Routes.Connectors.disconnect(name))
            draft = SheetDraft(sheet: answer.settings)
            serverError = nil
            let key: String.LocalizationValue =
                answer.revoked ? "settings.connectors.disconnected" : "settings.connectors.disconnected.not_revoked"
            model.toasts.show(ToastItem(SettingsCopy.string(key), symbol: "person.crop.circle.badge.minus"))
        } catch {
            serverError = error
        }
    }

    /// A secret the server refused (the address it was kept for changed) opens its input.
    private func openReplace(for error: APIError) {
        guard case .invalid(let field?, _) = error,
            draft?.sheet.fields.first(where: { $0.key == field })?.kind == .secret
        else { return }
        replacing.insert(field)
    }
}

/// The fields of a sheet, apart from the screen so the snapshots draw it from a fixture.
struct FeatureSheetForm: View {
    @Binding var draft: SheetDraft
    var showProblems = false
    var serverError: APIError?
    @Binding var replacing: Set<String>
    var openAccounts: () -> Void = {}

    var body: some View {
        Section {
            Text(draft.sheet.what)
                .font(.hub.footnote)
                .foregroundStyle(.secondary)
                .listRowBackground(Color.clear)
                .accessibilityIdentifier("configure.what")
        }
        ForEach(draft.sheet.fields) { field in
            Section {
                SheetFieldView(
                    field: field, draft: $draft, replacing: $replacing, openAccounts: openAccounts)
            } header: {
                // An iOS form shows a text field's value, not its name.
                #if os(iOS)
                    if [.text, .url, .host, .number].contains(field.kind) { Text(field.label) }
                #endif
            } footer: {
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    if let problem = problem(field) {
                        Label(problem, systemImage: "exclamationmark.circle.fill")
                            .foregroundStyle(Color.hub.statusAttentionText)
                            .accessibilityIdentifier("configure.problem.\(field.key)")
                    }
                    if let help = field.help, !help.isEmpty { Text(help) }
                    if field.from == "server" { Text(SettingsCopy.string("settings.configure.from_server")) }
                }
                .font(.hub.footnote)
            }
        }
    }

    private func problem(_ field: SheetField) -> String? {
        if let detail = serverError?.problem(on: field.key) { return detail }
        if draft.secretsToRetype.contains(field.key) { return SettingsCopy.string("settings.configure.problem.retype") }
        guard showProblems, let problem = draft.problems[field.key] else { return nil }
        return Self.text(problem)
    }

    static func text(_ problem: SheetDraft.Problem) -> String {
        switch problem {
        case .required: SettingsCopy.string("settings.configure.problem.required")
        case .number: SettingsCopy.string("settings.configure.problem.number")
        case .range(let minimum, let maximum):
            SettingsCopy.string("settings.configure.problem.range \(minimum ?? 0) \(maximum ?? Int(Int32.max))")
        case .oneOf: SettingsCopy.string("settings.configure.problem.one_of")
        case .retype: SettingsCopy.string("settings.configure.problem.retype")
        }
    }
}

/// One field, drawn by its kind.
private struct SheetFieldView: View {
    let field: SheetField
    @Binding var draft: SheetDraft
    @Binding var replacing: Set<String>
    let openAccounts: () -> Void

    var body: some View {
        switch field.kind {
        case .text, .url, .host, .number: textField
        case .choice:
            Picker(field.label, selection: textBinding) {
                ForEach(field.choices) { choice in Text(choice.label).tag(choice.value) }
            }
            .accessibilityIdentifier("configure.field.\(field.key)")
        case .toggle:
            Toggle(field.label, isOn: Binding(
                get: { if case .bool(let on)? = draft.value(field) { on } else { false } },
                set: { draft.set(field.key, .bool($0)) }))
            .accessibilityIdentifier("configure.field.\(field.key)")
        case .secret: SecretFieldView(field: field, draft: $draft, replacing: $replacing)
        case .list: ListFieldView(field: field, draft: $draft)
        case .objects: ObjectsFieldView(field: field, draft: $draft)
        case .signIn:
            LabeledContent(field.label) {
                if field.set == true {
                    Label(SettingsCopy.string("settings.configure.sign_in.set"), systemImage: "checkmark.circle.fill")
                        .foregroundStyle(Color.hub.statusOkText)
                } else {
                    Button(SettingsCopy.string("settings.configure.sign_in.open"), action: openAccounts)
                        .buttonStyle(.borderless)
                        .accessibilityIdentifier("configure.sign_in.\(field.key)")
                }
            }
        case .unknown:
            LabeledContent(field.label) {
                Text(SettingsCopy.string("settings.configure.unsupported")).foregroundStyle(.secondary)
            }
        }
    }

    private var textBinding: Binding<String> {
        Binding(
            get: { draft.value(field)?.text ?? "" },
            set: { text in
                if field.kind == .number, let number = Int(text.trimmingCharacters(in: .whitespaces)) {
                    draft.set(field.key, .number(Double(number)))
                } else {
                    draft.set(field.key, text.isEmpty && field.value == nil ? .null : .string(text))
                }
            })
    }

    private var textField: some View {
        TextField(field.label, text: textBinding, prompt: field.placeholder.map { Text($0) })
            .autocorrectionDisabled()
            #if os(iOS)
                .textInputAutocapitalization(.never)
                .keyboardType(field.kind == .url ? .URL : field.kind == .number ? .numberPad : .default)
            #endif
            .accessibilityIdentifier("configure.field.\(field.key)")
    }
}

/// A secret: "•••• set" with Replace and Remove, or a secure field while it is typed. Never shown.
private struct SecretFieldView: View {
    let field: SheetField
    @Binding var draft: SheetDraft
    @Binding var replacing: Set<String>

    private var typing: Bool {
        field.set != true || replacing.contains(field.key) || draft.secretsToRetype.contains(field.key)
            || draft.edits[field.key] != nil
    }

    var body: some View {
        if typing {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                #if os(iOS)
                    Text(field.label).font(.hub.footnote).foregroundStyle(.secondary)
                #endif
                HStack {
                    SecureField(field.label, text: Binding(
                        get: { draft.value(field)?.text ?? "" },
                        set: { draft.set(field.key, .string($0)) }),
                        prompt: Text(field.placeholder ?? field.label))
                        .accessibilityIdentifier("configure.secret.\(field.key)")
                    if field.set == true {
                        Button(SettingsCopy.string("settings.configure.secret.keep")) {
                            draft.keep(field.key)
                            replacing.remove(field.key)
                        }
                        .buttonStyle(.borderless)
                        .font(.hub.footnote)
                    }
                }
            }
        } else {
            LabeledContent(field.label) {
                HStack(spacing: Spacing.m) {
                    Text(draft.isSet(field) ? SettingsCopy.string("settings.configure.secret.set") : SettingsCopy.string("settings.configure.secret.removed"))
                        .foregroundStyle(.secondary)
                        .fixedSize()
                        .accessibilityIdentifier("configure.secret_state.\(field.key)")
                    Button(SettingsCopy.string("settings.configure.secret.replace")) { replacing.insert(field.key) }
                        .buttonStyle(.borderless)
                        .accessibilityIdentifier("configure.replace.\(field.key)")
                    if draft.isSet(field) {
                        Button(SettingsCopy.string("settings.configure.secret.remove"), role: .destructive) { draft.remove(field.key) }
                            .buttonStyle(.borderless)
                            .disabled(field.required)
                            .accessibilityIdentifier("configure.remove.\(field.key)")
                    }
                }
            }
        }
    }
}

/// A list of short values: each one with its remove button, a field (or the choices) to add one.
private struct ListFieldView: View {
    let field: SheetField
    @Binding var draft: SheetDraft
    @State private var adding = ""

    private var items: [JSONValue] { draft.value(field)?.items ?? [] }

    var body: some View {
        Text(field.label).font(.hub.rowTitle)
        ForEach(Array(items.enumerated()), id: \.offset) { index, item in
            HStack {
                Text(field.item == .choice ? field.choiceLabel(item.text) : item.text)
                Spacer()
                Button {
                    var kept = items
                    kept.remove(at: index)
                    draft.set(field.key, .array(kept))
                } label: {
                    Image(systemName: "minus.circle.fill").foregroundStyle(.secondary)
                }
                .buttonStyle(.borderless)
                .accessibilityLabel(SettingsCopy.string("settings.configure.remove_item \(item.text)"))
            }
        }
        if field.item == .choice {
            let left = field.choices.filter { choice in !items.contains(.string(choice.value)) }
            if !left.isEmpty {
                Menu(SettingsCopy.string("settings.configure.add")) {
                    ForEach(left) { choice in
                        Button(choice.label) { draft.set(field.key, .array(items + [.string(choice.value)])) }
                    }
                }
                .accessibilityIdentifier("configure.add.\(field.key)")
            }
        } else {
            HStack {
                TextField(SettingsCopy.string("settings.configure.add"), text: $adding)
                    .autocorrectionDisabled()
                    #if os(iOS)
                        .textInputAutocapitalization(.never)
                        .keyboardType(field.item == .number ? .numbersAndPunctuation : .default)
                    #endif
                    .onSubmit(add)
                    .accessibilityIdentifier("configure.add.\(field.key)")
                Button(action: add) { Image(systemName: "plus.circle.fill") }
                    .buttonStyle(.borderless)
                    .disabled(adding.trimmingCharacters(in: .whitespaces).isEmpty)
                    .accessibilityLabel(SettingsCopy.string("settings.configure.add"))
            }
        }
    }

    private func add() {
        let text = adding.trimmingCharacters(in: .whitespaces)
        guard !text.isEmpty else { return }
        let value: JSONValue = field.item == .number ? (Double(text).map(JSONValue.number) ?? .string(text)) : .string(text)
        draft.set(field.key, .array(items + [value]))
        adding = ""
    }
}

/// A list of small forms (a connector): each one on a line with its remove button, and a short
/// form to add one. Editing one is removing it and adding it again; its token stays when left out.
private struct ObjectsFieldView: View {
    let field: SheetField
    @Binding var draft: SheetDraft
    @State private var adding: [String: String] = [:]
    @State private var open = false
    @Environment(\.connectorActions) private var connectorActions

    private var items: [JSONValue] { draft.value(field)?.items ?? [] }

    var body: some View {
        Text(field.label).font(.hub.rowTitle)
        if items.isEmpty {
            Text(SettingsCopy.string("settings.configure.objects.empty")).font(.hub.footnote).foregroundStyle(.secondary)
        }
        ForEach(Array(items.enumerated()), id: \.offset) { index, item in
            if let signedIn = ConnectorSignedIn(item: item) {
                // Removed by Disconnect, which revokes it, never by the list's minus.
                SignedInConnectorRow(
                    title: title(item), name: value(item, field.keyField ?? "name") ?? "", url: value(item, "url"),
                    signedIn: signedIn, actions: connectorActions)
            } else {
                plainRow(index: index, item: item)
            }
        }
        if field.offersSignIn, let connectorActions {
            if let signIn = connectorActions.signIn {
                Button(SettingsCopy.string("settings.connectors.sign_in"), systemImage: "person.badge.key", action: signIn)
                    .accessibilityIdentifier("connector.sign_in")
            } else {
                Text(SettingsCopy.string("settings.connectors.web_only")).font(.hub.footnote).foregroundStyle(.secondary)
            }
        }
        addGroup
    }

    private func plainRow(index: Int, item: JSONValue) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(title(item))
                if let url = value(item, "url") { Text(url).font(.hub.footnote).foregroundStyle(.secondary) }
            }
            Spacer()
            Button {
                var kept = items
                kept.remove(at: index)
                draft.set(field.key, .array(kept))
            } label: {
                Image(systemName: "minus.circle.fill").foregroundStyle(.secondary)
            }
            .buttonStyle(.borderless)
            .accessibilityLabel(SettingsCopy.string("settings.configure.remove_item \(title(item))"))
        }
    }

    private var addGroup: some View {
        DisclosureGroup(SettingsCopy.string("settings.configure.add"), isExpanded: $open) {
            ForEach(field.fields) { sub in
                if sub.kind == .secret {
                    SecureField(sub.label, text: text(sub.key), prompt: Text(sub.placeholder ?? sub.label))
                } else if sub.kind == .choice {
                    Picker(sub.label, selection: text(sub.key, default: sub.choices.first?.value ?? "")) {
                        ForEach(sub.choices) { choice in Text(choice.label).tag(choice.value) }
                    }
                } else if sub.kind == .toggle {
                    Toggle(sub.label, isOn: Binding(get: { adding[sub.key] == "true" }, set: { adding[sub.key] = $0 ? "true" : "false" }))
                } else {
                    TextField(sub.label, text: text(sub.key), prompt: sub.placeholder.map { Text($0) })
                        .autocorrectionDisabled()
                        #if os(iOS)
                            .textInputAutocapitalization(.never)
                        #endif
                }
            }
            Button(SettingsCopy.string("settings.configure.add"), action: add)
                .disabled(field.fields.contains { $0.required && (adding[$0.key] ?? "").trimmingCharacters(in: .whitespaces).isEmpty })
        }
        .accessibilityIdentifier("configure.add.\(field.key)")
    }

    private func text(_ key: String, default fallback: String = "") -> Binding<String> {
        Binding(get: { adding[key] ?? fallback }, set: { adding[key] = $0 })
    }

    private func value(_ item: JSONValue, _ key: String) -> String? {
        guard case .object(let object) = item, case .string(let text)? = object[key], !text.isEmpty else { return nil }
        return text
    }

    private func title(_ item: JSONValue) -> String {
        value(item, "label") ?? value(item, field.keyField ?? "name") ?? "—"
    }

    private func add() {
        var object: [String: JSONValue] = [:]
        for sub in field.fields {
            let raw = (adding[sub.key] ?? (sub.kind == .choice ? sub.choices.first?.value ?? "" : "")).trimmingCharacters(in: .whitespaces)
            guard !raw.isEmpty else { continue }
            object[sub.key] = sub.kind == .toggle ? .bool(raw == "true") : .string(raw)
        }
        draft.set(field.key, .array(items + [.object(object)]))
        adding = [:]
        open = false
    }
}
