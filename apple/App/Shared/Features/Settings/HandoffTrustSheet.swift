import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Ordinateurs: which of the user's computers run by themselves the handoffs the hub signs
/// (hub-api.md §6.2). The app can only ask: each computer says yes itself, with the line it runs
/// there, signed with its own key. Nothing here approves.
struct HandoffTrustSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var trust: HandoffTrust?
    @State private var error: APIError?
    @State private var working: String?

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text(SettingsCopy.string("settings.computers.intro"))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                        .listRowBackground(Color.clear)
                }
                if let trust {
                    if trust.computers.isEmpty {
                        Section { Text(SettingsCopy.string("settings.computers.empty")).foregroundStyle(.secondary) }
                    }
                    ForEach(trust.computers) { computer in
                        Section {
                            TrustedComputerRow(
                                computer: computer, fingerprint: trust.fingerprint, working: working == computer.computer,
                                ask: { Task { await ask(computer.computer) } },
                                withdraw: { Task { await withdraw(computer) } })
                        }
                    }
                    Section {
                    } footer: {
                        Text(SettingsCopy.string("settings.computers.fingerprint \(trust.fingerprint)"))
                            .font(.hub.footnote.monospaced())
                            .textSelection(.enabled)
                    }
                } else if let error {
                    Section {
                        if case .notFound = error {
                            SettingsNotice(symbol: "info.circle", tone: .secondary, text: SettingsCopy.string("settings.computers.off"))
                        } else {
                            SettingsErrorRow(error: error) { Task { await load() } }
                        }
                    }
                } else {
                    Section { ProgressView().frame(maxWidth: .infinity) }
                }
            }
            .formStyle(.grouped)
            .navigationTitle(SettingsCopy.string("settings.computers.title"))
            #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(CommonCopy.done) { dismiss() }
                }
            }
            .refreshable { await load() }
        }
        #if os(macOS)
            .frame(minWidth: 480, idealWidth: 540, minHeight: 440, idealHeight: 560)
        #endif
        .task { await load() }
    }

    private func load() async {
        do {
            trust = try await model.repository.client.send(Routes.HandoffTrust.get())
            error = nil
        } catch {
            self.error = error
        }
    }

    private func replace(_ computer: TrustedComputer) {
        guard var current = trust else { return }
        if let index = current.computers.firstIndex(where: { $0.computer == computer.computer }) {
            current.computers[index] = computer
        } else {
            current.computers.append(computer)
        }
        trust = current
    }

    private func ask(_ name: String) async {
        working = name
        defer { working = nil }
        do {
            replace(try await model.repository.client.send(Routes.HandoffTrust.ask(name)).computer)
            model.toasts.show(ToastItem(SettingsCopy.string("settings.computers.asked \(name)"), symbol: "paperplane"))
        } catch {
            model.toasts.show(ToastItem(FeatureConfigureSheet.message(for: error), symbol: "exclamationmark.triangle.fill"))
            await load()
        }
    }

    private func withdraw(_ computer: TrustedComputer) async {
        guard let request = computer.request else { return }
        working = computer.computer
        defer { working = nil }
        do {
            replace(try await model.repository.client.send(Routes.HandoffTrust.withdraw(request.id)).computer)
        } catch {
            model.toasts.show(ToastItem(FeatureConfigureSheet.message(for: error), symbol: "exclamationmark.triangle.fill"))
            await load()
        }
    }
}

/// One computer: its state in words, where to approve while it waits (its handoff list, and a
/// line built here from a fixed template as a convenience), and what the app may do (ask,
/// withdraw). No text of the server is ever offered as a command.
struct TrustedComputerRow: View {
    let computer: TrustedComputer
    /// The hub's key, the only server value the line to copy is built from, once checked.
    let fingerprint: String
    var working = false
    let ask: () -> Void
    let withdraw: () -> Void

    var body: some View {
        Label {
            Text(Self.statusText(computer))
                .accessibilityIdentifier("computer.status.\(computer.computer)")
        } icon: {
            Image(systemName: symbol).foregroundStyle(tone)
        }
        if computer.status == .waiting, let request = computer.request {
            if let commands = TrustCommands(requestID: request.id, fingerprint: fingerprint) {
                Text(SettingsCopy.string("settings.computers.approve_there \(computer.computer)"))
                    .accessibilityIdentifier("computer.where.\(computer.computer)")
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text(SettingsCopy.string("settings.computers.approve_line"))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                    Text(commands.approve)
                        .font(.hub.footnote.monospaced())
                        .textSelection(.enabled)
                        .accessibilityIdentifier("computer.approve.\(computer.computer)")
                    Button(CommonCopy.copy, systemImage: "doc.on.doc") { Clipboard.copy(commands.approve) }
                        .buttonStyle(.borderless)
                        .font(.hub.footnote.weight(.semibold))
                }
            } else {
                Text(SettingsCopy.string("settings.computers.open_there \(computer.computer)"))
                    .accessibilityIdentifier("computer.where.\(computer.computer)")
            }
            Button(SettingsCopy.string("settings.computers.withdraw"), role: .destructive, action: withdraw)
                .disabled(working)
                .accessibilityIdentifier("computer.withdraw.\(computer.computer)")
        }
        if computer.canAsk {
            Button(action: ask) {
                HStack {
                    Text(SettingsCopy.string("settings.computers.ask \(computer.computer)"))
                    if working {
                        Spacer()
                        ProgressView().controlSize(.small)
                    }
                }
            }
            .disabled(working)
            .accessibilityIdentifier("computer.ask.\(computer.computer)")
        }
    }

    static func statusText(_ computer: TrustedComputer) -> String {
        let name = computer.computer
        return switch computer.status {
        case .none: SettingsCopy.string("settings.computers.status.none \(name)")
        case .waiting: SettingsCopy.string("settings.computers.status.waiting \(name)")
        case .approved: SettingsCopy.string("settings.computers.status.approved \(name)")
        case .refused: SettingsCopy.string("settings.computers.status.refused \(name)")
        case .withdrawn: SettingsCopy.string("settings.computers.status.withdrawn \(name)")
        case .outdated: SettingsCopy.string("settings.computers.status.outdated \(name)")
        case .unknown: SettingsCopy.string("settings.computers.status.unknown \(name)")
        }
    }

    private var symbol: String {
        switch computer.status {
        case .approved: "checkmark.seal.fill"
        case .waiting: "hourglass"
        case .refused: "xmark.octagon.fill"
        case .outdated: "key.fill"
        case .withdrawn, .none, .unknown: "desktopcomputer"
        }
    }

    private var tone: Color {
        switch computer.status {
        case .approved: .hub.statusOkText
        case .waiting: .hub.statusPendingText
        case .refused, .outdated: .hub.statusAttentionText
        case .withdrawn, .none, .unknown: .secondary
        }
    }
}
