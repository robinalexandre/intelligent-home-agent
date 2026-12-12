import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// The foot of a session's transcript when its computer can be talked to (DESIGN §6.7): the
/// prompts it waits on, the messages sent from the app and where each stands, and the composer.
/// Read again every few seconds while shown; there is no push for a prompt yet.
struct SessionRemotePanel: View {
    let session: SessionSummary
    /// Reads the transcript's new messages: a reply arrives through the uploader.
    let refreshTranscript: @MainActor () async -> Void

    @Environment(SessionsRemoteStore.self) private var remote
    @Environment(Router.self) private var router
    @Environment(ToastCenter.self) private var toasts
    @State private var draft = ""
    @State private var mode = "default"
    @State private var draftKey = UUID().uuidString.lowercased()
    @State private var isSending = false
    @State private var problem: String?
    @FocusState private var composerFocused: Bool

    static let pollEvery: Duration = .seconds(4)
    /// A finished message stays under the transcript this long, so its outcome is seen.
    static let finishedShownFor: TimeInterval = 15 * 60

    private var machine: RemoteMachine? { remote.machine(session.machine) }
    private var prompts: [RemotePrompt] { remote.pending(for: session.id) }

    private var shownCommands: [RemoteCommand] {
        let now = HubClock.now
        let all = remote.commands(for: session.id)
        let active = all.filter(\.state.isActive)
        let lastFinished = all.first { !$0.state.isActive }
            .flatMap { command -> RemoteCommand? in
                guard let at = command.finishedAt ?? command.createdAt, now.timeIntervalSince(at) < Self.finishedShownFor else { return nil }
                return command
            }
        return active + (lastFinished.map { [$0] } ?? [])
    }

    /// Shown when the computer can take a message, when something waits, or when the user turned
    /// this computer on and something is missing on its side.
    var isVisible: Bool {
        remote.isAvailable && (remote.canDrive(session) || !prompts.isEmpty || !shownCommands.isEmpty || machine?.enabled == true)
    }

    var body: some View {
        VStack(spacing: 0) {
            // Keeps the poll alive while nothing shows yet (the overview not read).
            Color.clear.frame(height: 0)
            if isVisible {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    // The oldest first: it expires first. The others follow once it is answered.
                    if let first = prompts.first {
                        RemotePromptCard(prompt: first)
                            .id(first.id)
                        if prompts.count > 1 {
                            Text(SessionsRemoteCopy.string("sessions.remote.prompt.more \(prompts.count - 1)"))
                                .font(.hub.footnote)
                                .foregroundStyle(.secondary)
                        }
                    }
                    ForEach(shownCommands) { commandRow($0) }
                    if remote.canDrive(session) {
                        if let machine, !machine.online {
                            Text(SessionsRemoteCopy.string("sessions.remote.composer.offline \(remote.overview?.queueHours.default ?? 48)"))
                                .font(.hub.footnote)
                                .foregroundStyle(.secondary)
                        }
                        composer
                    } else if let machine {
                        blockedLine(machine)
                    }
                    if let problem {
                        Text(SessionsRemoteCopy.markdown(problem))
                            .font(.hub.footnote)
                            .foregroundStyle(Color.hub.statusAttentionText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .padding(.horizontal, Spacing.l)
                .padding(.vertical, Spacing.s)
                .frame(maxWidth: 680)
                .frame(maxWidth: .infinity)
                .background(.bar)
                .overlay(alignment: .top) { Divider() }
            }
        }
        .task(id: session.id) { await poll() }
    }

    // MARK: Parts

    private var composer: some View {
        HStack(alignment: .bottom, spacing: Spacing.s) {
            Menu {
                Picker(SessionsRemoteCopy.string("sessions.remote.composer.mode"), selection: $mode) {
                    ForEach(remote.overview?.permissionModes ?? RemoteOverview.knownModes, id: \.self) { mode in
                        Text(SessionsRemoteCopy.mode(mode)).tag(mode)
                    }
                }
            } label: {
                Label(SessionsRemoteCopy.mode(mode), systemImage: mode == "plan" ? "list.bullet.clipboard" : "slider.horizontal.3")
                    .labelStyle(.iconOnly)
                    .frame(minWidth: HubSize.touchTarget, minHeight: HubSize.touchTarget)
            }
            .menuIndicator(.hidden)
            .buttonStyle(.borderless)
            .fixedSize()
            .accessibilityLabel(SessionsRemoteCopy.string("sessions.remote.composer.mode"))
            .accessibilityValue(SessionsRemoteCopy.mode(mode))
            .help(SessionsRemoteCopy.mode(mode))

            TextField(SessionsRemoteCopy.string("sessions.remote.composer.placeholder"), text: $draft, axis: .vertical)
                .lineLimit(1...6)
                .textFieldStyle(.roundedBorder)
                .focused($composerFocused)
                .disabled(isSending)
                .onSubmit(sendDraft)
                .accessibilityIdentifier("SessionComposer")

            Button(action: sendDraft) {
                Label(SessionsRemoteCopy.string("sessions.remote.composer.send"), systemImage: "arrow.up.circle.fill")
                    .labelStyle(.iconOnly)
                    .font(.title2)
                    .frame(minWidth: HubSize.touchTarget, minHeight: HubSize.touchTarget)
            }
            .buttonStyle(.plain)
            .foregroundStyle(canSend ? Color.hub.tint : .secondary)
            .disabled(!canSend)
            .keyboardShortcut(.return, modifiers: .command)
        }
    }

    private var canSend: Bool {
        !isSending && !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private func commandRow(_ command: RemoteCommand) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            StatusGlyph(SessionsRemoteCopy.tone(of: command))
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(SessionsRemoteCopy.state(of: command))
                    .font(.hub.rowContext.weight(.medium))
                if let text = command.text, !text.isEmpty {
                    Text(SessionsCopy.redacted(text))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
                if let detail = command.detail, !detail.isEmpty, command.state == .failed || command.state == .running {
                    Text(SessionsCopy.redacted(detail))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                        .lineLimit(2)
                }
            }
            Spacer(minLength: Spacing.s)
            if command.state.isActive, !command.stopRequested {
                Button(SessionsRemoteCopy.string("sessions.remote.command.cancel"), role: .destructive) {
                    cancel(command)
                }
                .buttonStyle(.borderless)
                .font(.hub.rowContext)
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func blockedLine(_ machine: RemoteMachine) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            StatusGlyph(SessionsRemoteCopy.statusTone(of: machine))
            Text(SessionsRemoteCopy.markdown("\(machine.machine) · \(SessionsRemoteCopy.status(of: machine, now: HubClock.now))"))
                .font(.hub.footnote)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: Spacing.s)
            Button(SessionsRemoteCopy.string("sessions.remote.composer.settings")) {
                router.open(.settings(.section(.sessions)))
            }
            .buttonStyle(.borderless)
            .font(.hub.footnote)
        }
    }

    // MARK: Actions

    private func sendDraft() {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard canSend, !text.isEmpty else { return }
        isSending = true
        problem = nil
        let message = RemoteSend(sessionID: session.id, text: String(text.prefix(20_000)), permissionMode: mode == "default" ? nil : mode)
        Task {
            defer { isSending = false }
            do throws(APIError) {
                _ = try await remote.send(message, key: draftKey)
                draft = ""
                draftKey = UUID().uuidString.lowercased()
                toasts.show(ToastItem(SessionsRemoteCopy.string("sessions.remote.toast.sent"), symbol: "paperplane", duration: 3))
                await remote.refresh(session: session.id)
            } catch {
                problem = SessionsRemoteCopy.message(for: error)
                if error.sessionRemoteRefusal != nil { await remote.refreshOverview() }
            }
        }
    }

    private func cancel(_ command: RemoteCommand) {
        Task {
            do throws(APIError) {
                try await remote.cancel(command)
            } catch {
                problem = SessionsRemoteCopy.message(for: error)
            }
        }
    }

    /// The overview once, then the session's messages and prompts every few seconds; the
    /// transcript too while something runs, and once more when it ended.
    private func poll() async {
        if remote.overview == nil { await remote.refreshOverview() }
        var wasBusy = false
        while !Task.isCancelled, remote.isAvailable {
            await remote.refresh(session: session.id)
            let busy = remote.commands(for: session.id).contains(where: \.state.isActive) || !prompts.isEmpty
            if busy || wasBusy { await refreshTranscript() }
            wasBusy = busy
            try? await Task.sleep(for: Self.pollEvery)
        }
    }
}
