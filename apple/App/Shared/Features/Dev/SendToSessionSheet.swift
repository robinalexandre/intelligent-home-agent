import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// "Envoyer à la session" (DESIGN §6.3): a failed run, a review comment, a conflict or a hunk
/// to explain, as the message the hub writes for the item's coding session (hub-api.md §8.4).
/// The sheet shows where it goes (the PR's session, a new session on a computer, or why none can
/// take it) and the text, editable. Nothing leaves before "Envoyer": the hub never sends one by
/// itself. A hunk's message goes in the draft's `permission_mode` (plan): the session only reads.
struct SendToSessionSheet: View {
    let request: SessionMessageDraftRequest

    @Environment(DevStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @Environment(Router.self) private var router
    @Environment(\.openURL) private var openURL
    @Environment(\.dismiss) private var dismiss
    @State private var phase = Phase.loading
    @State private var text = ""
    @State private var edited = false
    /// One key per text: a second tap on the same message queues nothing more.
    @State private var key = Self.newKey()
    @State private var isSending = false
    @State private var sendError: String?
    @State private var confirmsDiscard = false
    @State private var isClosing = false

    enum Phase: Equatable {
        case loading
        case ready(SessionMessageDraft)
        case failed(APIError)
        case sent(SessionMessageDraft.Target)

        var isSent: Bool {
            if case .sent = self { return true }
            return false
        }
    }

    var body: some View {
        Form {
            subject
            switch phase {
            case .loading:
                Section {
                    ForEach(0..<3, id: \.self) { SkeletonRow(seed: $0 + 1, density: .compact) }
                } header: {
                    Text(DevCopy.string("dev.session.preparing"))
                }
            case .failed(let error) where Self.headMoved(error):
                // The files were read before a push: asking again would fail the same way.
                Section {
                    EmptyState(
                        DevCopy.string("dev.session.failed"), detail: DevCopy.string("dev.session.head_moved"),
                        symbol: "arrow.triangle.2.circlepath", actionTitle: DevCopy.string("dev.files.reload"),
                        actionSymbol: "arrow.clockwise"
                    ) {
                        let id = request.about.id
                        close()
                        Task { await store.loadFiles(pr: id) }
                    }
                    .listRowInsets(EdgeInsets())
                }
            case .failed(let error):
                Section {
                    EmptyState(
                        DevCopy.string("dev.session.failed"), detail: Self.loadFailure(error),
                        symbol: "exclamationmark.triangle", actionTitle: CommonCopy.retry, actionSymbol: "arrow.clockwise"
                    ) { Task { await load() } }
                    .listRowInsets(EdgeInsets())
                }
            case .ready(let draft):
                destination(draft)
                message(draft)
            case .sent(let target):
                sent(target)
            }
        }
        .formStyle(.grouped)
        .navigationTitle(DevCopy.string("dev.session.title"))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                if case .sent = phase {
                    Button(CommonCopy.done, systemImage: "checkmark") { close() }
                        .devSheetButton()
                } else {
                    Button(CommonCopy.cancel, systemImage: "xmark") {
                        if edited { confirmsDiscard = true } else { close() }
                    }
                    .devSheetButton()
                }
            }
            if case .ready(let draft) = phase {
                ToolbarItem(placement: .confirmationAction) {
                    Button(DevCopy.string("dev.session.send"), systemImage: "paperplane.fill") { send(draft) }
                        .devProminent()
                        .devSheetButton()
                        .disabled(!canSend(draft))
                }
            }
        }
        .interactiveDismissDisabled(edited && !isClosing)
        .confirmationDialog(CommonCopy.discardTitle, isPresented: $confirmsDiscard, titleVisibility: .visible) {
            Button(CommonCopy.discardConfirm, role: .destructive) { close() }
            Button(CommonCopy.discardKeep, role: .cancel) {}
        }
        .sensoryFeedback(.success, trigger: phase) { _, new in new.isSent }
        .sensoryFeedback(.error, trigger: sendError) { _, new in new != nil }
        .task(id: request) { await load() }
        .presentationDetents([.large])
        #if os(macOS)
        .frame(minWidth: DevMetrics.delegateSheetWidth, minHeight: DevMetrics.delegateSheetHeight)
        #endif
    }

    // MARK: What it is about

    @ViewBuilder private var subject: some View {
        Section {
            switch request.about.kind {
            case .pr:
                if let pr = store.pullRequest(request.about.id) { PullRequestRow(pr: pr) }
            case .build:
                if let run = store.run(request.about.id) { RunRow(run: run) }
            }
            Label(Self.topicLine(request, hunk: askedHunk), systemImage: Self.topicSymbol(request.topic))
                .font(.subheadline)
                .foregroundStyle(.secondary)
            if let question = request.question {
                QuotedText(question)
                    .accessibilityLabel(DevCopy.string("dev.files.question.label \(question)"))
            }
        }
    }

    /// The hunk asked about, as the files screen last read it, for its lines.
    private var askedHunk: DiffHunk? {
        guard let hunk = request.hunk else { return nil }
        return store.files(pr: request.about.id).value?.file(hunk.path)?.hunks.first { $0.index == hunk.index }
    }

    static func topicLine(_ request: SessionMessageDraftRequest, hunk: DiffHunk? = nil) -> String {
        switch request.topic {
        case .ci: request.check.map { DevCopy.string("dev.session.topic.check \($0)") } ?? DevCopy.string("dev.session.topic.ci")
        case .comment: DevCopy.string("dev.session.topic.comment")
        case .conflict: DevCopy.string("dev.session.topic.conflict")
        case .hunk:
            if let path = request.hunk?.path {
                if let range = hunk?.lineRange {
                    DevCopy.string("dev.session.topic.hunk \(path) \(range.lowerBound) \(range.upperBound)")
                } else {
                    DevCopy.string("dev.session.topic.hunk_file \(path)")
                }
            } else {
                DevCopy.string("dev.session.topic.hunk_any")
            }
        }
    }

    static func topicSymbol(_ topic: SessionMessageDraftRequest.Topic) -> String {
        switch topic {
        case .ci: "xmark.octagon"
        case .comment: "text.bubble"
        case .conflict: "arrow.triangle.merge"
        case .hunk: "text.magnifyingglass"
        }
    }

    // MARK: Where it goes

    @ViewBuilder
    private func destination(_ draft: SessionMessageDraft) -> some View {
        Section {
            switch draft.target {
            case .session(let session):
                LabeledContent {
                    Text(Self.place([session.machine, session.place ?? session.repo, session.branch]))
                        .font(.hub.ref(.footnote))
                        .lineLimit(1)
                        .truncationMode(.middle)
                } label: {
                    Label(session.displayTitle ?? DevCopy.string("dev.session.untitled"), systemImage: "terminal")
                        .lineLimit(2)
                }
                if session.open {
                    Label(DevCopy.string("dev.session.open_in_terminal"), systemImage: "hourglass")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            case .start(let start):
                Label {
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        Text(DevCopy.string("dev.session.new \(start.machine)"))
                        Text(Self.place([start.repo, start.branch]))
                            .font(.hub.ref(.footnote))
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                            .truncationMode(.middle)
                    }
                } icon: {
                    Image(systemName: "plus.rectangle.on.rectangle")
                }
            case .nowhere(let reason):
                Label(Self.reason(reason), systemImage: "desktopcomputer.trianglebadge.exclamationmark")
                    .font(.subheadline)
                    .foregroundStyle(Color.hub.statusAttentionText)
                    .fixedSize(horizontal: false, vertical: true)
                Button(DevCopy.string("dev.session.open_sessions"), systemImage: "terminal") {
                    close()
                    router.open(.sessions(.list))
                }
            }
        } header: {
            Text(DevCopy.string("dev.session.destination"))
        } footer: {
            if !draft.canSend {
                Text(Self.refusal(draft.refusal))
                    .foregroundStyle(Color.hub.statusAttentionText)
            }
        }
    }

    static func place(_ parts: [String?]) -> String {
        parts.compactMap { $0?.isEmpty == false ? $0 : nil }.joined(separator: " · ")
    }

    static func reason(_ reason: SessionMessageDraft.Reason) -> String {
        switch reason {
        case .noComputer, .other: DevCopy.string("dev.session.reason.no_computer")
        case .noFolder: DevCopy.string("dev.session.reason.no_folder")
        case .noBranch: DevCopy.string("dev.session.reason.no_branch")
        }
    }

    /// Why this device may not drive a computer (hub-api.md §8.4).
    static func refusal(_ code: String?) -> String {
        switch code {
        case "no_passkey", "passkey_required": DevCopy.string("dev.session.refusal.passkey")
        default: DevCopy.string("dev.session.refusal.untrusted")
        }
    }

    // MARK: The message

    private func message(_ draft: SessionMessageDraft) -> some View {
        Section {
            TextField(DevCopy.string("dev.session.message"), text: textBinding, axis: .vertical)
                .lineLimit(6...24)
                .font(.hub.ref(.footnote))
                .labelsHidden()
                .multilineTextAlignment(.leading)
                .typesettingLanguage(.explicit(.init(identifier: "en")))
            if edited {
                Button(DevCopy.string("dev.session.restore"), systemImage: "arrow.uturn.backward") {
                    text = draft.text
                    edited = false
                    key = Self.newKey()
                }
                .font(.subheadline)
            }
        } header: {
            Text(DevCopy.string("dev.session.message"))
        } footer: {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                if let sendError {
                    Text(sendError).foregroundStyle(Color.hub.statusAttentionText)
                }
                if draft.isReadOnly {
                    Label(DevCopy.string("dev.session.plan_mode"), systemImage: "eye")
                }
                Text(DevCopy.string("dev.session.footnote"))
            }
        }
    }

    private var textBinding: Binding<String> {
        Binding {
            text
        } set: { value in
            guard value != text else { return }
            text = String(value.prefix(SessionMessageLimits.text))
            edited = true
            sendError = nil
            // Another text is another message: the hub must not take it for the one before.
            key = Self.newKey()
        }
    }

    private func canSend(_ draft: SessionMessageDraft) -> Bool {
        guard draft.canSend, !isSending, !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return false }
        if case .nowhere = draft.target { return false }
        return true
    }

    // MARK: Sent

    @ViewBuilder
    private func sent(_ target: SessionMessageDraft.Target) -> some View {
        Section {
            Label {
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(Self.sentLine(target)).font(.body.weight(.semibold))
                    Text(DevCopy.string("dev.session.sent.detail"))
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            } icon: {
                Image(systemName: "checkmark.circle.fill").foregroundStyle(Color.hub.statusOk)
            }
            if case .session(let session) = target {
                Button(DevCopy.string("dev.session.show"), systemImage: "terminal") {
                    close()
                    router.open(.sessions(.transcript(id: session.id, message: nil)))
                }
            } else {
                Button(DevCopy.string("dev.session.open_sessions"), systemImage: "terminal") {
                    close()
                    router.open(.sessions(.list))
                }
            }
        }
    }

    static func sentLine(_ target: SessionMessageDraft.Target) -> String {
        switch target {
        case .session(let session): DevCopy.string("dev.session.sent \(session.machine)")
        case .start(let start): DevCopy.string("dev.session.started \(start.machine)")
        case .nowhere: DevCopy.string("dev.session.sent.short")
        }
    }

    // MARK: Server

    static func newKey() -> String { UUID().uuidString.lowercased() }

    static func loadFailure(_ error: APIError) -> String {
        switch error {
        case .server(_, "nothing_to_send"?, _): DevCopy.string("dev.session.nothing")
        case .server(_, "head_moved"?, _): DevCopy.string("dev.session.head_moved")
        case .notFound: DevCopy.string("dev.session.gone")
        default: ErrorCopy.message(for: DevErrors.errorCase(error, dataFrom: nil))
        }
    }

    /// `409 head_moved`: the PR got a push since its files were read.
    static func headMoved(_ error: APIError) -> Bool {
        if case .server(_, "head_moved"?, _) = error { return true }
        return false
    }

    /// What the queue answered no with, in words: the computer's switches, the trust of this device.
    static func sendFailure(_ error: APIError) -> String? {
        guard case .server(_, let code?, _) = error else {
            if case .notFound = error { return DevCopy.string("dev.session.gone") }
            return nil
        }
        switch code {
        case "remote_off": return DevCopy.string("dev.session.error.remote_off")
        case "no_runner": return DevCopy.string("dev.session.error.no_runner")
        case "computer_off": return DevCopy.string("dev.session.error.computer_off")
        case "no_repo": return DevCopy.string("dev.session.reason.no_folder")
        case "untrusted_pairing": return refusal(code)
        case "no_passkey", "passkey_required": return refusal(code)
        default: return nil
        }
    }

    private func load() async {
        if case .sent = phase { return }
        phase = .loading
        do throws(APIError) {
            let draft = try await store.sessionDraft(request)
            if !edited { text = draft.text }
            phase = .ready(draft)
        } catch {
            if error == .cancelled { return }
            phase = .failed(error)
        }
    }

    private func send(_ draft: SessionMessageDraft) {
        guard canSend(draft) else { return }
        isSending = true
        sendError = nil
        let target = draft.target
        Task {
            defer { isSending = false }
            do throws(APIError) {
                _ = try await store.sendToSession(text, to: target, key: key, permissionMode: draft.permissionMode)
                edited = false
                phase = .sent(target)
            } catch {
                if let words = Self.sendFailure(error) {
                    sendError = words
                } else {
                    DevActions(store: store, toasts: toasts, router: router, openURL: openURL).failed(error, retry: nil)
                }
            }
        }
    }

    private func close() {
        isClosing = true
        Task { @MainActor in dismiss() }
    }
}
