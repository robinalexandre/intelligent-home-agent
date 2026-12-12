import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI

/// "Conversation" in a GitHub PR's detail (DESIGN §6.3, hub-api.md §7.4, `dev_pr_actions`): the
/// comments and review threads as GitHub shows them now, with their reactions. Where the server
/// may act: Répondre in a review thread, Commenter, and Réagir on the PR and on each comment.
/// Every action sends the head commit shown here.
struct PullRequestConversationSection: View {
    let pr: PullRequest

    @Environment(DevStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @Environment(Router.self) private var router
    @Environment(\.openURL) private var openURL
    @State private var composing: PullRequestCommentDraft?
    @State private var isReacting = false

    private var actions: DevActions { DevActions(store: store, toasts: toasts, router: router, openURL: openURL) }
    private var isOffline: Bool { store.state.error?.isConnectivity == true }

    var body: some View {
        let loaded = store.conversation(pr: pr.id)
        DetailSection(DevCopy.string("dev.conversation.title"), count: loaded.value.map { $0.comments.count }) {
            switch loaded {
            case .cached(let talk, _), .fresh(let talk, _), .failed(_, let talk?):
                content(talk)
            case .failed(let error, nil):
                failure(error)
            case .empty:
                loading
            }
        }
        .task(id: LoadKey(pr: pr.id, updated: pr.updated)) { await store.loadConversation(pr: pr.id) }
        .sheet(item: $composing) { draft in
            PullRequestCommentSheet(prID: pr.id, draft: draft)
        }
    }

    /// The conversation is read again when the PR moved.
    private struct LoadKey: Hashable {
        let pr: String
        let updated: Date?
    }

    // MARK: Content

    @ViewBuilder
    private func content(_ talk: PullRequestConversation) -> some View {
        let acts = talk.canAct && !isOffline
        let threads = talk.threads
        if talk.draft {
            note(DevCopy.string("dev.conversation.is_draft"), symbol: "pencil.circle")
            Divider()
        }
        if threads.isEmpty {
            Text(DevCopy.string("dev.conversation.none"))
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .padding(Spacing.cardPadding)
        }
        ForEach(Array(threads.enumerated()), id: \.element.id) { index, thread in
            if index > 0 { Divider().padding(.leading, Spacing.cardPadding) }
            ThreadView(thread: thread, acts: acts) { comment, reaction in
                react(reaction, on: comment.id, author: comment.author, head: talk.head)
            } reply: {
                composing = PullRequestCommentDraft(
                    target: .reply(to: thread.id), head: talk.head,
                    subject: DevCopy.string("dev.conversation.reply_to \(thread.root.author) \(thread.root.file ?? pr.ref)"))
            }
            .padding(.horizontal, Spacing.cardPadding)
            .padding(.vertical, Spacing.m)
        }
        if talk.truncated {
            Divider()
            note(DevCopy.string("dev.conversation.truncated"), symbol: "scissors")
        }
        Divider()
        if acts {
            HStack(spacing: Spacing.s) {
                Button(DevCopy.string("dev.conversation.comment"), systemImage: "text.bubble") {
                    composing = PullRequestCommentDraft(target: .conversation, head: talk.head, subject: pr.ref)
                }
                ReactionMenu(label: DevCopy.string("dev.conversation.react_pr"), isDisabled: isReacting) { reaction in
                    react(reaction, on: PullRequestReactionRequest.onPullRequest, author: nil, head: talk.head)
                }
            }
            .font(.footnote.weight(.semibold))
            .buttonStyle(.bordered)
            .buttonBorderShape(.capsule)
            .controlSize(.small)
            .tint(Color.hub.tint)
            .padding(Spacing.cardPadding)
        } else if talk.canAct {
            note(CommonCopy.unavailableOffline, symbol: "wifi.slash")
        } else {
            note(DevCopy.string("dev.conversation.read_only"), symbol: "lock")
        }
    }

    private func react(_ reaction: PullRequestReaction, on target: String, author: String?, head: String) {
        isReacting = true
        Task {
            defer { isReacting = false }
            await actions.onConversation(DevCopy.string("dev.conversation.reacted"), symbol: "face.smiling") {
                () async throws(APIError) in try await store.react(pr: pr.id, head: head, on: target, reaction)
            }
        }
    }

    private func note(_ text: String, symbol: String) -> some View {
        Label(text, systemImage: symbol)
            .font(.footnote)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
            .padding(Spacing.cardPadding)
    }

    private var loading: some View {
        VStack(spacing: 0) {
            ForEach(0..<2, id: \.self) { SkeletonRow(seed: $0, density: .compact) }
        }
        .padding(.horizontal, Spacing.cardPadding)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(DevCopy.string("dev.conversation.loading"))
    }

    private func failure(_ error: APIError) -> some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            Label {
                Text(ErrorCopy.message(for: DevErrors.errorCase(error, dataFrom: nil)))
                    .fixedSize(horizontal: false, vertical: true)
            } icon: {
                Image(systemName: error.isConnectivity ? "wifi.slash" : "exclamationmark.triangle")
            }
            .font(.subheadline)
            .foregroundStyle(.secondary)
            Button(CommonCopy.retry, systemImage: "arrow.clockwise") {
                Task { await store.loadConversation(pr: pr.id) }
            }
            .font(.subheadline.weight(.semibold))
            .buttonStyle(.bordered)
            .buttonBorderShape(.capsule)
            .tint(Color.hub.tint)
        }
        .padding(Spacing.cardPadding)
    }
}

// MARK: - A thread

/// A review thread (its place in the diff, then its comments) or a conversation comment alone.
private struct ThreadView: View {
    let thread: PullRequestThread
    let acts: Bool
    let react: (PullRequestComment, PullRequestReaction) -> Void
    let reply: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            if let place {
                Label(place, systemImage: "doc.text")
                    .font(.hub.ref(.caption))
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                    .truncationMode(.middle)
            }
            ForEach(Array(thread.comments.enumerated()), id: \.element.id) { index, comment in
                CommentView(comment: comment, acts: acts) { react(comment, $0) }
                    .padding(.leading, index > 0 ? Spacing.l : 0)
            }
            if acts && thread.isReview {
                Button(DevCopy.string("dev.conversation.reply"), systemImage: "arrowshape.turn.up.left", action: reply)
                    .font(.footnote.weight(.semibold))
                    .buttonStyle(.borderless)
                    .tint(Color.hub.tint)
                    .hubTouchTarget(width: false)
                    .padding(.leading, thread.comments.count > 1 ? Spacing.l : 0)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// "src/a.py, ligne 12 · obsolète".
    private var place: String? {
        let root = thread.root
        guard let file = root.file else { return nil }
        let spot = root.line.map { DevCopy.string("dev.conversation.on_line \(file) \($0)") } ?? file
        return root.outdated ? "\(spot) · \(DevCopy.string("dev.conversation.outdated"))" : spot
    }
}

/// One comment: who, when, the text as plain quoted lines, its reactions, and Réagir.
private struct CommentView: View {
    let comment: PullRequestComment
    let acts: Bool
    let react: (PullRequestReaction) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.xs) {
                Text(verbatim: comment.author)
                    .font(.subheadline.weight(.semibold))
                    .lineLimit(1)
                if comment.bot {
                    Text(DevCopy.string("dev.conversation.bot"))
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                if let at = comment.at {
                    Text(verbatim: "· " + RelativeAge().ago(at))
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
            .accessibilityElement(children: .combine)
            if !comment.text.isEmpty {
                QuotedText(comment.text)
            }
            let shown = comment.shownReactions
            if !shown.isEmpty || acts {
                FlowLayout(spacing: Spacing.xs, lineSpacing: Spacing.xs) {
                    ForEach(shown) { item in
                        Text(verbatim: "\(item.reaction.emoji) \(item.count)")
                            .font(.footnote.monospacedDigit())
                            .padding(.horizontal, Spacing.s)
                            .padding(.vertical, Spacing.xxs)
                            .background(.fill.tertiary, in: .capsule)
                            .accessibilityLabel(
                                DevCopy.string("dev.conversation.reaction_count \(ReactionMenu.name(item.reaction)) \(item.count)"))
                    }
                    if acts {
                        ReactionMenu(label: DevCopy.string("dev.conversation.react_to \(comment.author)"), compact: true, perform: react)
                    }
                }
            }
        }
    }
}

// MARK: - Reactions

/// "Réagir": GitHub's eight reactions, each read by its name.
struct ReactionMenu: View {
    let label: String
    var compact = false
    var isDisabled = false
    let perform: (PullRequestReaction) -> Void

    var body: some View {
        Menu {
            ForEach(PullRequestReaction.allCases) { reaction in
                Button {
                    perform(reaction)
                } label: {
                    Text(verbatim: "\(reaction.emoji)  \(Self.name(reaction))")
                }
                .accessibilityLabel(Self.name(reaction))
            }
        } label: {
            if compact {
                Image(systemName: "face.smiling")
                    .font(.footnote)
                    .padding(.horizontal, Spacing.s)
                    .padding(.vertical, Spacing.xxs)
                    .background(.fill.quaternary, in: .capsule)
            } else {
                Label(DevCopy.string("dev.conversation.react"), systemImage: "face.smiling")
            }
        }
        .menuIndicator(.hidden)
        .fixedSize()
        .disabled(isDisabled)
        .accessibilityLabel(label)
        .help(label)
    }

    static func name(_ reaction: PullRequestReaction) -> String {
        switch reaction {
        case .thumbsUp: DevCopy.string("dev.reaction.thumbs_up")
        case .thumbsDown: DevCopy.string("dev.reaction.thumbs_down")
        case .laugh: DevCopy.string("dev.reaction.laugh")
        case .confused: DevCopy.string("dev.reaction.confused")
        case .heart: DevCopy.string("dev.reaction.heart")
        case .hooray: DevCopy.string("dev.reaction.hooray")
        case .rocket: DevCopy.string("dev.reaction.rocket")
        case .eyes: DevCopy.string("dev.reaction.eyes")
        }
    }
}

// MARK: - The comment sheet

/// What a comment sheet posts: where, at which head commit, and the words that name it.
struct PullRequestCommentDraft: Identifiable {
    let id = UUID()
    let target: PullRequestCommentTarget
    let head: String
    let subject: String
}

/// "Commenter sur GitHub" or "Répondre sur GitHub": the text, then "Publier". Posted on GitHub
/// as the server's account at the head commit shown; refused when a push came in between, said
/// inline. One key per text, so a double tap posts once.
struct PullRequestCommentSheet: View {
    let prID: String
    let draft: PullRequestCommentDraft

    @Environment(DevStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var key = Self.newKey()
    /// The head sent; a push in between moves it to the one read again, for another try.
    @State private var head: String?
    @State private var isPosting = false
    @State private var postError: String?
    @State private var confirmsDiscard = false
    @State private var isClosing = false
    @FocusState private var isFocused: Bool

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Label(draft.subject, systemImage: symbol)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .lineLimit(3)
                        .truncationMode(.middle)
                }
                Section {
                    TextField(DevCopy.string("dev.conversation.text"), text: binding, axis: .vertical)
                        .lineLimit(5...16)
                        .focused($isFocused)
                } footer: {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        if let postError {
                            Text(postError).foregroundStyle(Color.hub.statusAttentionText)
                        }
                        Text(DevCopy.string("dev.conversation.post_footnote \(String(currentHead.prefix(7)))"))
                    }
                }
            }
            .formStyle(.grouped)
            .navigationTitle(title)
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.cancel, systemImage: "xmark") {
                        if text.isEmpty { close() } else { confirmsDiscard = true }
                    }
                    .devSheetButton()
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(DevCopy.string("dev.conversation.post"), systemImage: "paperplane.fill") { post() }
                        .devProminent()
                        .devSheetButton()
                        .disabled(!canPost)
                }
            }
        }
        .interactiveDismissDisabled(!text.isEmpty && !isClosing)
        .confirmationDialog(CommonCopy.discardTitle, isPresented: $confirmsDiscard, titleVisibility: .visible) {
            Button(CommonCopy.discardConfirm, role: .destructive) { close() }
            Button(CommonCopy.discardKeep, role: .cancel) {}
        }
        .sensoryFeedback(.error, trigger: postError) { _, new in new != nil }
        .presentationDetents([.medium, .large])
        .onAppear { isFocused = true }
        #if os(macOS)
        .frame(minWidth: DevMetrics.sheetWidth, minHeight: DevMetrics.sheetHeight)
        #endif
    }

    private var currentHead: String { head ?? draft.head }

    private var title: String {
        if case .reply = draft.target { return DevCopy.string("dev.conversation.reply.title") }
        return DevCopy.string("dev.conversation.comment.title")
    }

    private var symbol: String {
        switch draft.target {
        case .conversation: "text.bubble"
        case .reply: "arrowshape.turn.up.left"
        case .line: "text.line.first.and.arrowtriangle.forward"
        }
    }

    private var binding: Binding<String> {
        Binding {
            text
        } set: { value in
            guard value != text else { return }
            text = PullRequestCommentLimits.clip(value)
            postError = nil
            // Another text is another comment: the hub must not take it for the one before.
            key = Self.newKey()
        }
    }

    private var canPost: Bool {
        !isPosting && !currentHead.isEmpty && !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    static func newKey() -> String { UUID().uuidString.lowercased() }

    private func post() {
        guard canPost else { return }
        isPosting = true
        postError = nil
        let request = draft.target.request(head: currentHead, text: text.trimmingCharacters(in: .whitespacesAndNewlines))
        Task {
            defer { isPosting = false }
            do throws(APIError) {
                try await store.comment(pr: prID, request, key: key)
                toasts.show(ToastItem(DevCopy.string("dev.conversation.posted"), symbol: "checkmark.bubble", symbolColor: .hub.statusOk))
                close()
            } catch {
                failed(error)
            }
        }
    }

    private func failed(_ error: APIError) {
        if DevStore.isHeadMoved(error) {
            postError = DevCopy.string("dev.conversation.head_moved")
            // The conversation was read again: a reply or a conversation comment may go at the
            // new head once seen; a line comment stays on the line it was read at.
            if case .line = draft.target { return }
            if let fresh = store.conversation(pr: prID).value?.head, !fresh.isEmpty, fresh != currentHead {
                head = fresh
                key = Self.newKey()
            }
            return
        }
        postError =
            switch error {
            case .offline, .timedOut, .transport: CommonCopy.unavailableOffline
            case .server, .cancelled, .decoding, .encoding, .notPaired: CommonCopy.sendFailed
            default: ErrorCopy.message(for: DevErrors.errorCase(error, dataFrom: nil))
            }
    }

    private func close() {
        isClosing = true
        Task { @MainActor in dismiss() }
    }
}
