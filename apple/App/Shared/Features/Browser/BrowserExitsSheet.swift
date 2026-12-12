import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// The remote browser's exits and the rule of each site (hub-api.md §31), one screen for iOS and
/// the Mac: direct, a VPN in a country, the home connection through one of the tailnet's exit
/// nodes. Edited as a draft and sent with one Save. Offered only where the hub answers.
struct BrowserExitsSheet: View {
    let loaded: BrowserExits

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var draft: BrowserExitsDraft
    @State private var site = ""
    @State private var target = "direct"
    @State private var saving = false
    @State private var problem: String?

    init(loaded: BrowserExits) {
        self.loaded = loaded
        _draft = State(initialValue: BrowserExitsDraft(loaded))
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text(BrowserCopy.string("exits.intro")).font(.hub.footnote).foregroundStyle(.secondary)
                        .listRowBackground(Color.clear)
                }
                exitsSection
                rulesSection
                if let problem {
                    Section { SettingsNotice(symbol: "exclamationmark.triangle.fill", tone: Color.hub.statusPendingText, text: problem) }
                }
            }
            .formStyle(.grouped)
            .navigationTitle(BrowserCopy.string("exits.title"))
            #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.cancel) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(BrowserCopy.string("exits.save")) { Task { await save() } }
                        .disabled(saving)
                        .accessibilityIdentifier("exits.save")
                }
            }
        }
        #if os(macOS)
            .frame(minWidth: 480, idealWidth: 540, minHeight: 520, idealHeight: 640)
        #endif
    }

    private func offered(_ kind: BrowserExit.Kind) -> Bool {
        loaded.available.contains(kind.rawValue) || draft.exit(kind) != nil
    }

    private func isOn(_ kind: BrowserExit.Kind) -> Binding<Bool> {
        Binding(get: { draft.exit(kind) != nil }, set: { draft.set(kind, on: $0) })
    }

    @ViewBuilder private var exitsSection: some View {
        Section(BrowserCopy.string("exits.section.exits")) {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(BrowserCopy.string("exits.direct"))
                Text(BrowserCopy.string("exits.direct.note")).font(.hub.footnote).foregroundStyle(.secondary)
            }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("exit.direct")
            if offered(.vpn) {
                Toggle(BrowserCopy.string("exits.vpn"), isOn: isOn(.vpn))
                    .accessibilityIdentifier("exit.vpn")
                if let vpn = draft.exit(.vpn) {
                    TextField(
                        BrowserCopy.string("exits.country"),
                        text: Binding(get: { vpn.country ?? "" }, set: { draft.setCountry($0) }),
                        prompt: Text(BrowserCopy.string("exits.country.hint"))
                    )
                    .accessibilityIdentifier("exit.vpn.country")
                    if vpn.unavailable { note(BrowserCopy.string("exits.unavailable")) }
                }
            }
            if offered(.home) {
                Toggle(BrowserCopy.string("exits.home"), isOn: isOn(.home))
                    .accessibilityIdentifier("exit.home")
                if let home = draft.exit(.home) {
                    if home.unavailable { note(BrowserCopy.string("exits.unavailable")) }
                    nodes(selected: home.node ?? "")
                }
            }
        }
    }

    @ViewBuilder private func nodes(selected: String) -> some View {
        if let nodes = loaded.nodes {
            if nodes.isEmpty {
                note(BrowserCopy.string("exits.nodes.none"))
            } else {
                Text(BrowserCopy.string("exits.node")).font(.hub.footnote).foregroundStyle(.secondary)
                ForEach(nodes) { node in
                    Button {
                        draft.setNode(node.id)
                    } label: {
                        HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                            Image(systemName: node.id == selected ? "checkmark.circle.fill" : "circle")
                                .foregroundStyle(node.id == selected ? Color.accentColor : .secondary)
                            VStack(alignment: .leading, spacing: Spacing.xxs) {
                                Text(node.name)
                                Text(Self.line(node))
                                    .font(.hub.footnote)
                                    .foregroundStyle(node.type == .userspace ? Color.hub.statusPendingText : .secondary)
                            }
                            Spacer(minLength: 0)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityElement(children: .combine)
                    .accessibilityAddTraits(node.id == selected ? .isSelected : [])
                    .accessibilityIdentifier("exit.node.\(node.id)")
                }
            }
        } else {
            note(BrowserCopy.string("exits.nodes.unreachable"))
        }
    }

    /// What a node is, in words: a Linux node forwards packets, the others open the connections
    /// again and can trip a bot check.
    static func line(_ node: ExitNode) -> String {
        let kind =
            switch node.type {
            case .kernel: BrowserCopy.string("exits.node.kernel")
            case .userspace: BrowserCopy.string("exits.node.userspace")
            case .unknown: BrowserCopy.string("exits.node.unknown")
            }
        return node.online ? kind : "\(kind) \(BrowserCopy.string("exits.node.offline"))"
    }

    @ViewBuilder private var rulesSection: some View {
        Section {
            if draft.rules.isEmpty {
                note(BrowserCopy.string("exits.rules.empty"))
            }
            ForEach(draft.rules) { rule in
                HStack(alignment: .firstTextBaseline) {
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        Text(rule.domain)
                        if rule.unavailable { note(BrowserCopy.string("exits.rule.unavailable")) }
                    }
                    Spacer(minLength: Spacing.s)
                    Picker(
                        BrowserCopy.string("exits.exit_for \(rule.domain)"),
                        selection: Binding(get: { rule.exit }, set: { draft.setRule(rule.domain, exit: $0) })
                    ) {
                        ForEach(draft.exits) { Text(label($0)).tag($0.id) }
                    }
                    .labelsHidden()
                    Button(role: .destructive) {
                        draft.removeRule(rule.domain)
                    } label: {
                        Image(systemName: "minus.circle")
                    }
                    .buttonStyle(.borderless)
                    .accessibilityLabel(BrowserCopy.string("exits.remove_for \(rule.domain)"))
                }
                .accessibilityIdentifier("rule.\(rule.domain)")
            }
            TextField(BrowserCopy.string("exits.site"), text: $site, prompt: Text(verbatim: "shop.example"))
                .autocorrectionDisabled()
                #if os(iOS)
                    .textInputAutocapitalization(.never)
                    .keyboardType(.URL)
                #endif
                .onSubmit(addRule)
                .accessibilityIdentifier("exits.site")
            Picker(BrowserCopy.string("exits.goes_through"), selection: $target) {
                ForEach(draft.exits) { Text(label($0)).tag($0.id) }
            }
            Button(BrowserCopy.string("exits.add"), action: addRule)
                .disabled(SiteRule.normalized(site).isEmpty)
                .accessibilityIdentifier("exits.add")
        } header: {
            Text(BrowserCopy.string("exits.rules"))
        } footer: {
            Text(BrowserCopy.string("exits.rules.footer"))
        }
    }

    private func note(_ text: String) -> some View {
        Text(text).font(.hub.footnote).foregroundStyle(.secondary)
    }

    private func label(_ exit: BrowserExit) -> String {
        switch exit.kind {
        case .direct: BrowserCopy.string("exits.direct")
        case .vpn: BrowserCopy.string("exits.vpn")
        case .home: BrowserCopy.string("exits.home")
        case .unknown: exit.id
        }
    }

    private func addRule() {
        guard draft.addRule(domain: site, exit: target) else { return }
        site = ""
    }

    private func save() async {
        saving = true
        problem = nil
        defer { saving = false }
        do {
            _ = try await model.repository.client.send(Routes.Browser.saveExits(draft.update))
            model.toasts.show(ToastItem(BrowserCopy.string("exits.saved"), symbol: "checkmark.circle"))
            dismiss()
        } catch {
            problem = FeatureConfigureSheet.message(for: error)
        }
    }
}
