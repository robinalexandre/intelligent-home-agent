import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI

/// Réglages › Mises à jour: the version the server runs, the release waiting with its notes, a
/// button to look now (or, on a server older than that route, that it looks once a day), the mode, and Install with its live status (hub-api.md §24). Hidden when
/// the hub says no updates (API level below 2); a hub that answers `404 not_found` says so here.
struct UpdatesSettings: View {
    @Environment(AppModel.self) private var model

    private var store: ServerUpdatesStore { model.serverUpdates }

    var body: some View {
        Form {
            if store.presence == .absent {
                Section {
                    Text(SettingsCopy.string("settings.updates.absent"))
                } footer: {
                    SettingsFooter(SettingsCopy.string("settings.updates.absent.footer"))
                }
            } else if let updates = store.updates {
                UpdatesForm(updates: updates, store: store)
            } else if store.problem == nil {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
            if let problem = store.problem {
                Section {
                    Text(UpdatesCopy.problem(problem))
                        .foregroundStyle(Color.hub.statusAttentionText)
                        .accessibilityIdentifier("updates.problem")
                }
            }
        }
        .task(id: model.capabilities.offersUpdates) { await store.load() }
        .refreshable { await store.load() }
    }
}

/// The sections of a loaded state: what is drawn by the snapshots too.
struct UpdatesForm: View {
    let updates: ServerUpdates
    let store: ServerUpdatesStore

    var body: some View {
        Section {
            LabeledContent(SettingsCopy.string("settings.updates.running"), value: updates.current)
            if let latest = updates.latest, ServerVersion.isNewer(latest.version, than: updates.current) {
                LabeledContent(SettingsCopy.string("settings.updates.latest"), value: latest.version)
            } else {
                Text(SettingsCopy.string("settings.updates.up_to_date"))
                    .foregroundStyle(.secondary)
            }
            LabeledContent(SettingsCopy.string("settings.updates.checked")) {
                if let checked = updates.checkedAt ?? store.lastChecked {
                    Text(checked, style: .relative)
                } else {
                    Text(SettingsCopy.string("settings.updates.never_checked"))
                }
            }
            if store.checksOnlyDaily {
                Text(SettingsCopy.string("settings.updates.check.daily"))
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .accessibilityIdentifier("updates.check.daily")
            } else {
                Button {
                    Task { await store.check() }
                } label: {
                    HStack {
                        Text(SettingsCopy.string(store.isWorking ? "settings.updates.checking" : "settings.updates.check"))
                        if store.isWorking {
                            Spacer()
                            ProgressView()
                        }
                    }
                }
                .disabled(store.isWorking || store.installState != nil)
                .accessibilityIdentifier("updates.check")
            }
        }

        if let latest = updates.latest, ServerVersion.isNewer(latest.version, than: updates.current), !latest.notes.isEmpty {
            Section {
                ForEach(Array(latest.notes.enumerated()), id: \.offset) { _, line in
                    Label(line, systemImage: "sparkle")
                        .labelStyle(.titleAndIcon)
                }
            } header: {
                Text(SettingsCopy.string("settings.updates.whats_new"))
            }
        }

        installSection

        Section {
            Picker(
                SettingsCopy.string("settings.updates.mode"),
                selection: Binding(get: { updates.mode }, set: { mode in Task { await store.setMode(mode) } })
            ) {
                ForEach(UpdateMode.allCases, id: \.self) { mode in
                    Text(UpdatesCopy.mode(mode)).tag(mode)
                }
            }
            .accessibilityIdentifier("updates.mode")
        } footer: {
            SettingsFooter(SettingsCopy.string("settings.updates.mode.footer"))
        }
    }

    @ViewBuilder private var installSection: some View {
        if let state = store.installState {
            Section {
                ForEach(UpdatesCopy.steps, id: \.self) { step in
                    InstallStepRow(step: step, current: state)
                }
            } header: {
                Text(SettingsCopy.string("settings.updates.installing \(updates.status?.version ?? updates.latest?.version ?? "")"))
            }
            .accessibilityIdentifier("updates.progress")
        } else {
            if let result = store.lastResult {
                Section {
                    Label(
                        SettingsCopy.updateResult(result),
                        systemImage: result.state == .done ? "checkmark.circle.fill" : "exclamationmark.triangle.fill"
                    )
                    .foregroundStyle(result.state == .done ? Color.hub.statusOkText : Color.hub.statusAttentionText)
                    .accessibilityIdentifier("updates.result")
                }
            }
            if updates.canInstall, let latest = updates.latest {
                Section {
                    Button(SettingsCopy.string("settings.updates.install \(latest.version)")) {
                        Task { await store.install() }
                    }
                    .accessibilityIdentifier("updates.install")
                } footer: {
                    SettingsFooter(SettingsCopy.string("settings.updates.install.footer"))
                }
            } else if !updates.installable, updates.latest != nil {
                Section {
                    SettingsFooter(SettingsCopy.string("settings.updates.by_hand"))
                }
            }
        }
    }
}

/// One step of an install: done before the current one, spinning on it, quiet after.
private struct InstallStepRow: View {
    let step: UpdateStatus.State
    let current: UpdateStatus.State

    var body: some View {
        let order = UpdatesCopy.steps
        let position = order.firstIndex(of: step) ?? 0
        let now = order.firstIndex(of: current) ?? 0
        HStack {
            Text(UpdatesCopy.step(step))
                .foregroundStyle(position > now ? .secondary : .primary)
            Spacer()
            if position < now {
                Image(systemName: "checkmark.circle.fill").foregroundStyle(Color.hub.statusOk)
            } else if position == now {
                ProgressView()
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("updates.step.\(step.rawValue)")
    }
}

enum UpdatesCopy {
    static let steps: [UpdateStatus.State] = [.fetching, .restarting, .checking]

    static func step(_ state: UpdateStatus.State) -> String {
        switch state {
        case .restarting: SettingsCopy.string("settings.updates.step.restarting")
        case .checking: SettingsCopy.string("settings.updates.step.checking")
        default: SettingsCopy.string("settings.updates.step.fetching")
        }
    }

    static func mode(_ mode: UpdateMode) -> String {
        switch mode {
        case .ask: SettingsCopy.string("settings.updates.mode.ask")
        case .auto: SettingsCopy.string("settings.updates.mode.auto")
        case .never: SettingsCopy.string("settings.updates.mode.never")
        }
    }

    static func problem(_ problem: ServerUpdatesStore.Problem) -> String {
        switch problem {
        case .notLatest: SettingsCopy.string("settings.updates.problem.not_latest")
        case .notSetUp: SettingsCopy.string("settings.updates.by_hand")
        case .busy: SettingsCopy.string("settings.updates.problem.busy")
        case .refused: SettingsCopy.string("settings.updates.problem.refused")
        case .error(let error): ErrorCopy.message(for: error.settingsErrorCase())
        }
    }
}

// MARK: The offer when the app comes back

extension View {
    /// A new release the server can install, offered once per version after the app looked for
    /// it back in the foreground: its notes, Install and Pas maintenant.
    func serverUpdateOffer() -> some View {
        modifier(ServerUpdateOffer())
    }
}

private struct ServerUpdateOffer: ViewModifier {
    @Environment(AppModel.self) private var model

    /// Never over another sheet, a cover or the onboarding: it shows when they close.
    private var isShown: Binding<Bool> {
        Binding(
            get: {
                model.serverUpdates.proposal != nil && model.router.sheet == nil && model.router.cover == nil
            },
            set: { shown in
                if !shown, let proposal = model.serverUpdates.proposal { model.serverUpdates.decline(proposal.version) }
            })
    }

    func body(content: Content) -> some View {
        content.sheet(isPresented: isShown) {
            if let release = model.serverUpdates.proposal {
                UpdateOfferSheet(
                    release: release, install: { Task { await model.serverUpdates.install() } },
                    later: { model.serverUpdates.decline(release.version) })
            }
        }
    }
}

struct UpdateOfferSheet: View {
    let release: ServerRelease
    let install: () -> Void
    let later: () -> Void

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    ForEach(Array(release.notes.enumerated()), id: \.offset) { _, line in
                        Label(line, systemImage: "sparkle")
                    }
                } header: {
                    Text(SettingsCopy.string("settings.updates.offer.subtitle \(release.version)"))
                        .textCase(nil)
                }
                Section {
                    Button(SettingsCopy.string("settings.updates.install \(release.version)"), action: install)
                        .accessibilityIdentifier("updates.offer.install")
                    Button(SettingsCopy.string("settings.updates.offer.later"), role: .cancel, action: later)
                        .accessibilityIdentifier("updates.offer.later")
                }
            }
            .settingsForm()
            .navigationTitle(SettingsCopy.string("settings.updates.offer.title"))
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
        }
        .presentationDetents([.medium, .large])
        #if os(macOS)
        .frame(minWidth: 420, minHeight: 360)
        #endif
    }
}
