import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Réglages › Sessions, "Piloter les sessions depuis Lineup": one switch per computer (the
/// app's side), with what its own side says. Turning one on needs a trusted app; turning one
/// off cancels what waits for it. Hidden on a hub without `sessions_remote`.
struct SessionsRemoteSettingsSection: View {
    @Environment(SessionsRemoteStore.self) private var remote
    @State private var problem: String?

    var body: some View {
        if remote.isAvailable {
            Section {
                if let overview = remote.overview {
                    if overview.machines.isEmpty {
                        Text(SessionsRemoteCopy.string("sessions.remote.settings.empty"))
                            .font(.hub.rowContext)
                            .foregroundStyle(.secondary)
                    }
                    ForEach(overview.machines) { machine in
                        row(machine)
                    }
                } else if let error = remote.overviewError {
                    Text(SessionsRemoteCopy.message(for: error))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                } else {
                    ProgressView()
                }
                if let problem {
                    Text(SessionsRemoteCopy.markdown(problem))
                        .font(.hub.footnote)
                        .foregroundStyle(Color.hub.statusAttentionText)
                        .accessibilityIdentifier("SessionsRemoteProblem")
                }
            } header: {
                Text(SessionsRemoteCopy.string("sessions.remote.settings.header"))
            } footer: {
                Text(SessionsRemoteCopy.markdown(SessionsRemoteCopy.string("sessions.remote.settings.footer")))
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
            }
            .task { await remote.refreshOverview() }
        }
    }

    private func row(_ machine: RemoteMachine) -> some View {
        Toggle(isOn: binding(for: machine)) {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                HStack(spacing: Spacing.s) {
                    Image(systemName: SessionsCopy.machineSymbol(machine.machine))
                        .foregroundStyle(.secondary)
                        .accessibilityHidden(true)
                    Text(machine.machine).font(.hub.rowTitle)
                    StatusGlyph(SessionsRemoteCopy.statusTone(of: machine))
                }
                Text(SessionsRemoteCopy.markdown(SessionsRemoteCopy.status(of: machine, now: HubClock.now)))
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .accessibilityElement(children: .combine)
            .accessibilityLabel("\(SessionsRemoteCopy.string("sessions.remote.settings.toggle")), \(machine.machine)")
        }
        .disabled(remote.switching.contains(machine.machine))
    }

    private func binding(for machine: RemoteMachine) -> Binding<Bool> {
        Binding(
            get: { machine.enabled },
            set: { enabled in
                problem = nil
                Task {
                    do throws(APIError) {
                        try await remote.setEnabled(machine.machine, enabled)
                    } catch {
                        problem = SessionsRemoteCopy.message(for: error)
                    }
                }
            })
    }
}
