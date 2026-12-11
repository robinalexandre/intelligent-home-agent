import HubCore
import HubDesign
import SwiftUI

/// The conversation (DESIGN §7.13): the assistant's words as a readable column of markdown, the
/// user's as compact bubbles on the trailing side, the cards of what waits for the user's go in
/// line, and the composer pinned to the bottom edge.
struct ChatScreen: View {
    @Environment(ChatStore.self) private var store
    @Environment(AssistantCardStore.self) private var card
    @Environment(HubCapabilities.self) private var capabilities
    @Environment(Router.self) private var router
    @State private var player = VoicePlayer()
    @State private var recorder = VoiceRecorder()
    @State private var dropped: [URL] = []
    @State private var atEnd = true
    @State private var scroll = ScrollPosition(idType: String.self)
    @State private var scrollsByHand = false
    /// The `seq` of the last message seen: what comes after it is unread while the reader is up.
    @State private var seen: Int?

    var body: some View {
        content
            .safeAreaInset(edge: .bottom, spacing: 0) {
                if !store.isOff {
                    ChatComposer(recorder: recorder, dropped: $dropped)
                }
            }
            .safeAreaInset(edge: .top, spacing: 0) {
                OthersWaitingBanner()
            }
            #if os(macOS)
                .dropDestination(for: URL.self) { urls, _ in
                    let files = urls.filter(\.isFileURL)
                    guard !store.isOff, !files.isEmpty else { return false }
                    dropped = files
                    return true
                }
            #endif
            .environment(player)
            .navigationTitle(capabilities.assistantName)
            #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
            #endif
            #if os(macOS)
                .toolbar(removing: .title)
            #endif
            .toolbar {
                #if os(macOS)
                    ToolbarItem(placement: .navigation) { AssistantCardTitle() }
                #else
                    ToolbarItem(placement: .principal) { AssistantCardTitle() }
                #endif
            }
            .task { await store.load() }
            .onAppear {
                store.open()
                Task { await card.refresh(offered: AssistantScreen.offered(by: capabilities)) }
            }
            .onDisappear {
                store.close()
                player.stop()
                recorder.cancel()
            }
            .sensoryFeedback(.impact(weight: .light), trigger: store.arrivals)
            .sensoryFeedback(.success, trigger: store.approvals)
            .sensoryFeedback(.error, trigger: store.failures)
    }

    @ViewBuilder private var content: some View {
        if store.isOff {
            EmptyState(ChatCopy.string("chat.off"), symbol: "bubble.left.and.exclamationmark.bubble.right")
        } else if store.messages.isEmpty, store.outgoing.isEmpty, !store.state.working {
            if store.isLoaded {
                EmptyState(
                    ChatCopy.text("chat.empty.title \(capabilities.assistantName)"),
                    detail: ChatCopy.string("chat.empty.detail"), symbol: Place.chat.symbol, placement: .center)
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        } else {
            thread
        }
    }

    private var thread: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: Spacing.l) {
                if store.olderCursor != nil {
                    Button(ChatCopy.string("chat.older")) { Task { await store.loadOlder() } }
                        .buttonStyle(.borderless)
                        .font(.hub.footnote)
                        .frame(maxWidth: .infinity)
                        .disabled(store.isLoadingOlder)
                }
                let shown = store.shown
                ForEach(Array(shown.enumerated()), id: \.element.id) { index, message in
                    if let previous = index > 0 ? shown[index - 1] : nil, Self.startsNewMoment(message, after: previous) {
                        MomentSeparator(date: message.createdAt)
                    } else if index == 0 {
                        MomentSeparator(date: message.createdAt)
                    }
                    ChatMessageRow(message: message)
                        .id(message.id)
                }
                ForEach(store.outgoing) { entry in
                    OutgoingRow(entry: entry)
                }
                if store.state.working {
                    WorkingRow(state: store.state)
                        .transition(.opacity)
                }
            }
            .frame(maxWidth: HubSize.readingWidth)
            .padding(.horizontal, Spacing.screenMargin)
            .padding(.vertical, Spacing.l)
            .frame(maxWidth: .infinity)
            .animation(HubMotion.spring, value: store.messages.count)
            .animation(HubMotion.crossFade, value: store.state.working)
        }
        .defaultScrollAnchor(.bottom)
        .defaultScrollAnchor(.bottom, for: .sizeChanges)
        .scrollDismissesKeyboard(.interactively)
        .refreshable { await store.load() }
        .scrollPosition($scroll)
        .onScrollPhaseChange { _, phase in
            scrollsByHand = [.tracking, .interacting, .decelerating].contains(phase)
        }
        .onScrollGeometryChange(for: ScrollEnd.self) { ScrollEnd($0) } action: { old, new in
            switch new.step(from: old, atEnd: atEnd, byHand: scrollsByHand) {
            case .reached: atEnd = true
            case .left: atEnd = false
            case .outgrown: scroll.scrollTo(edge: .bottom)
            case .unchanged: break
            }
        }
        .onChange(of: atEnd) { _, end in
            if end { seen = store.lastSeq }
        }
        .onChange(of: store.lastSeq, initial: true) { _, last in
            if atEnd { seen = last }
        }
        .overlay(alignment: .bottomTrailing) {
            if !atEnd {
                JumpToBottomButton(unread: store.shown.unread(after: seen)) {
                    seen = store.lastSeq
                    withAnimation(HubMotion.spring) { scroll.scrollTo(edge: .bottom) }
                }
                .padding(Spacing.screenMargin)
                .transition(.scale.combined(with: .opacity))
            }
        }
        .animation(HubMotion.spring, value: atEnd)
    }

    /// A time line between messages more than 30 minutes apart.
    static func startsNewMoment(_ message: ChatMessage, after previous: ChatMessage) -> Bool {
        message.createdAt.timeIntervalSince(previous.createdAt) > 30 * 60
    }
}

/// "Aujourd'hui 15:58", "hier 09:12", "mardi 24 novembre 18:40".
private struct MomentSeparator: View {
    let date: Date

    var body: some View {
        Text(ChatCopy.moment(date))
            .font(.hub.meta)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity)
            .padding(.top, Spacing.xs)
            .accessibilityAddTraits(.isHeader)
    }
}

/// The assistant at work: what it says it does, and "Arrêter".
private struct WorkingRow: View {
    let state: ChatState
    @Environment(ChatStore.self) private var store
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        HStack(spacing: Spacing.s) {
            Image(systemName: "ellipsis")
                .symbolEffect(.variableColor.iterative, isActive: !reduceMotion)
                .foregroundStyle(Color.hub.assistantText)
                .accessibilityHidden(true)
            Text(state.progress ?? ChatCopy.string("chat.working"))
                .font(.hub.footnote)
                .foregroundStyle(.secondary)
                .lineLimit(2)
                .contentTransition(.opacity)
            Spacer(minLength: Spacing.s)
            if state.turn != nil {
                Button(ChatCopy.string("chat.stop"), systemImage: "stop.circle") {
                    Task { await store.cancelTurn() }
                }
                .labelStyle(.titleAndIcon)
                .buttonStyle(.borderless)
                .font(.hub.footnote)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(state.progress ?? ChatCopy.string("chat.working"))
    }
}

/// A message on its way, or that could not go: "Réessayer", "Supprimer".
private struct OutgoingRow: View {
    let entry: ChatStore.Outgoing
    @Environment(ChatStore.self) private var store

    var body: some View {
        VStack(alignment: .trailing, spacing: Spacing.xs) {
            UserBubble {
                VStack(alignment: .trailing, spacing: Spacing.s) {
                    if !entry.attachments.isEmpty {
                        AttachmentStrip(attachments: entry.attachments, removable: false)
                    }
                    if !entry.text.isEmpty { Text(entry.text) }
                }
            }
            .opacity(entry.failed == nil ? 0.6 : 1)
            if let error = entry.failed {
                HStack(spacing: Spacing.s) {
                    Label(ChatCopy.failure(error), systemImage: "exclamationmark.circle.fill")
                        .foregroundStyle(Color.hub.statusAttentionText)
                        .lineLimit(2)
                    Button(ChatCopy.string("chat.message.retry")) { Task { await store.retry(entry.id) } }
                    Button(ChatCopy.string("chat.message.discard"), role: .destructive) { store.discard(entry.id) }
                }
                .font(.hub.footnote)
                .buttonStyle(.borderless)
            } else {
                Text(ChatCopy.string("chat.message.sending"))
                    .font(.hub.meta)
                    .foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
    }
}

/// What waits in WhatsApp or Telegram: one line above the thread, opening the actions.
private struct OthersWaitingBanner: View {
    @Environment(ChatStore.self) private var store
    @Environment(Router.self) private var router

    var body: some View {
        if let thread = store.othersWaiting.first {
            Button {
                router.open(.chat(.waiting(thread: thread.id)))
            } label: {
                HStack(spacing: Spacing.s) {
                    Image(systemName: "hand.raised.fill")
                        .foregroundStyle(Color.hub.statusPending)
                        .accessibilityHidden(true)
                    Text(ChatCopy.text("chat.others \(thread.pending) \(thread.label)"))
                        .foregroundStyle(.primary)
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.right")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(.tertiary)
                        .accessibilityHidden(true)
                }
                .font(.hub.footnote)
                .padding(.horizontal, Spacing.screenMargin)
                .padding(.vertical, Spacing.s)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .background(.bar)
        }
    }
}
