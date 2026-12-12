import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// "Nouvelle session" (DESIGN §6.7): a computer that is ready, a repository it allows, an
/// optional branch, the mode and the first message. The session is listed at once and opens.
struct NewSessionSheet: View {
    @Environment(SessionsRemoteStore.self) private var remote
    @Environment(SessionsStore.self) private var sessions
    @Environment(Router.self) private var router
    @Environment(ToastCenter.self) private var toasts
    @Environment(\.dismiss) private var dismiss

    @State private var machine = ""
    @State private var repo = ""
    @State private var branch = ""
    @State private var mode = "default"
    @State private var text = ""
    @State private var isStarting = false
    @State private var problem: String?
    /// One key for the sheet: a start whose answer was lost and is tapped again starts once.
    @State private var key = UUID().uuidString.lowercased()

    private var ready: [RemoteMachine] { remote.overview?.ready ?? [] }
    private var chosen: RemoteMachine? { ready.first { $0.machine == machine } }
    private var trimmedBranch: String { branch.trimmingCharacters(in: .whitespaces) }
    private var branchIsValid: Bool { trimmedBranch.isEmpty || RemoteStart.isPlainBranch(trimmedBranch) }
    private var trimmedText: String { text.trimmingCharacters(in: .whitespacesAndNewlines) }

    private var canStart: Bool {
        !isStarting && chosen != nil && !(chosen?.repos.isEmpty ?? true) && branchIsValid && !trimmedText.isEmpty
    }

    var body: some View {
        Group {
            if remote.overview == nil {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if ready.isEmpty {
                EmptyState(
                    SessionsRemoteCopy.string("sessions.remote.new.none"), symbol: "laptopcomputer.slash", placement: .center,
                    actionTitle: SessionsRemoteCopy.string("sessions.remote.composer.settings"), actionSymbol: "gearshape"
                ) {
                    dismiss()
                    router.open(.settings(.section(.sessions)))
                }
            } else {
                form
            }
        }
        .navigationTitle(SessionsRemoteCopy.string("sessions.remote.new.title"))
        #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button { dismiss() } label: { Label(CommonCopy.cancel, systemImage: "xmark") }
            }
            ToolbarItem(placement: .confirmationAction) {
                Button(action: start) {
                    Label(SessionsRemoteCopy.string("sessions.remote.new.start"), systemImage: "play.fill")
                }
                .disabled(!canStart)
                .keyboardShortcut(.return, modifiers: .command)
            }
        }
        .onAppear(perform: pickDefaults)
        .task {
            await remote.refreshOverview()
            pickDefaults()
        }
        .onChange(of: machine) { _, _ in pickRepo() }
        .interactiveDismissDisabled(!trimmedText.isEmpty)
        .presentationDetents([.large])
        #if os(macOS)
            .frame(minWidth: 480, idealWidth: 560, minHeight: 460, idealHeight: 580)
        #endif
    }

    private var form: some View {
        Form {
            Section {
                Picker(SessionsRemoteCopy.string("sessions.remote.new.computer"), selection: $machine) {
                    ForEach(ready) { machine in
                        Label(machine.machine, systemImage: SessionsCopy.machineSymbol(machine.machine)).tag(machine.machine)
                    }
                }
                Picker(SessionsRemoteCopy.string("sessions.remote.new.repo"), selection: $repo) {
                    ForEach(chosen?.repos ?? []) { repo in
                        Text(repo.id).tag(repo.id)
                    }
                }
                .disabled(chosen?.repos.isEmpty ?? true)
                TextField(SessionsRemoteCopy.string("sessions.remote.new.branch"), text: $branch, prompt: Text(verbatim: "feat/export-csv"))
                    .autocorrectionDisabled()
                    #if os(iOS)
                    .textInputAutocapitalization(.never)
                    #endif
                    .accessibilityIdentifier("NewSessionBranch")
                if !branchIsValid {
                    Text(SessionsRemoteCopy.string("sessions.remote.new.branch.invalid"))
                        .font(.hub.footnote)
                        .foregroundStyle(Color.hub.statusAttentionText)
                }
                Picker(SessionsRemoteCopy.string("sessions.remote.composer.mode"), selection: $mode) {
                    ForEach(remote.overview?.permissionModes ?? RemoteOverview.knownModes, id: \.self) { mode in
                        Text(SessionsRemoteCopy.mode(mode)).tag(mode)
                    }
                }
            } footer: {
                Text(SessionsRemoteCopy.string("sessions.remote.new.branch.footer"))
            }
            if chosen?.repos.isEmpty == true {
                Section {
                    Text(SessionsRemoteCopy.named("sessions.remote.refusal.no_repo"))
                        .foregroundStyle(Color.hub.statusAttentionText)
                }
            }
            Section {
                TextField("", text: $text, prompt: Text(SessionsRemoteCopy.string("sessions.remote.composer.placeholder")), axis: .vertical)
                    .labelsHidden()
                    .accessibilityLabel(SessionsRemoteCopy.string("sessions.remote.new.prompt"))
                    .lineLimit(5...16)
                    .accessibilityIdentifier("NewSessionPrompt")
            } header: {
                Text(SessionsRemoteCopy.string("sessions.remote.new.prompt"))
            } footer: {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    if let problem {
                        Text(SessionsRemoteCopy.markdown(problem)).foregroundStyle(Color.hub.statusAttentionText)
                    }
                    Text(SessionsRemoteCopy.string("sessions.remote.new.footer"))
                }
            }
        }
        .formStyle(.grouped)
        .tint(Color.hub.tint)
        .disabled(isStarting)
    }

    private func pickDefaults() {
        if chosen == nil { machine = ready.first?.machine ?? "" }
        pickRepo()
    }

    private func pickRepo() {
        guard let chosen else { return }
        if !chosen.repos.contains(where: { $0.id == repo }) { repo = chosen.defaultRepo?.id ?? "" }
    }

    private func start() {
        guard canStart else { return }
        isStarting = true
        problem = nil
        let request = RemoteStart(
            machine: machine, repo: repo.isEmpty ? nil : repo, branch: trimmedBranch.isEmpty ? nil : trimmedBranch,
            text: String(trimmedText.prefix(20_000)), permissionMode: mode == "default" ? nil : mode)
        Task {
            defer { isStarting = false }
            do throws(APIError) {
                let command = try await remote.start(request, key: key)
                await sessions.refresh()
                dismiss()
                toasts.show(ToastItem(SessionsRemoteCopy.string("sessions.remote.new.waiting"), symbol: "play.circle", duration: 3))
                router.open(.sessions(.transcript(id: command.sessionID, message: nil)))
            } catch {
                problem = SessionsRemoteCopy.message(for: error)
                if error.sessionRemoteRefusal != nil { await remote.refreshOverview() }
            }
        }
    }
}
