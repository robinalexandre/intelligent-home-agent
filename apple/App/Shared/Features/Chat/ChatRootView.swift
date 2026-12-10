import HubCore
import HubDesign
import SwiftUI

/// The chat's screens (DESIGN §7.13): the conversation, the Mac's list of threads, and what
/// waits in another chat.
struct ChatRootView: View {
    let route: ChatRoute
    @Environment(AppModel.self) private var model

    var body: some View {
        Group {
            switch route {
            case .thread: ChatScreen()
            case .threads: ChatThreadsList()
            case .waiting(let thread): OtherThreadSheet(thread: thread)
            case .fill: ChatFillSheet()
            }
        }
        .environment(\.hubImageLoader, HubImageLoader { [images = model.images] name in
            try await images.data(for: name, kind: .chatFile)
        })
    }
}

/// Mac: the list column of "Discussion". The app's thread opens beside it at once; another chat
/// with actions waiting opens them in a sheet.
struct ChatThreadsList: View {
    @Environment(ChatStore.self) private var store
    @Environment(Router.self) private var router
    @Environment(HubCapabilities.self) private var capabilities

    var body: some View {
        List {
            Section {
                PaneLink(value: Route.chat(.thread)) {
                    ThreadRow(
                        title: ChatCopy.string("chat.threads.this"),
                        detail: store.messages.last.map(Self.preview) ?? ChatCopy.text("chat.empty.title \(capabilities.assistantName)"),
                        symbol: Place.chat.symbol,
                        pending: store.overview?.thread.pending ?? 0)
                }
            }
            if !store.othersWaiting.isEmpty {
                Section {
                    ForEach(store.othersWaiting) { thread in
                        Button {
                            router.open(.chat(.waiting(thread: thread.id)))
                        } label: {
                            ThreadRow(
                                title: thread.label,
                                detail: ChatCopy.text("chat.others \(thread.pending) \(thread.label)"),
                                symbol: "bubble.left.and.exclamationmark.bubble.right", pending: thread.pending)
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
        .navigationTitle(Place.chat.title)
        .task {
            if router.detail == nil { router.open(.chat(.thread)) }
            await store.refreshOverview()
        }
    }

    /// The last message in one line, as plain text.
    static func preview(_ message: ChatMessage) -> String {
        let text = message.kind == .voice ? (message.transcript ?? ChatCopy.string("chat.voice.record")) : message.text
        return SessionsCopy.plainSnippet(text).replacingOccurrences(of: "\n", with: " ")
    }
}

private struct ThreadRow: View {
    let title: String
    let detail: String
    let symbol: String
    let pending: Int

    var body: some View {
        HStack(spacing: Spacing.m) {
            Image(systemName: symbol)
                .font(.title3)
                .foregroundStyle(Color.hub.assistantText)
                .frame(width: 28)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(title).font(.hub.rowTitle.weight(pending > 0 ? .semibold : .regular))
                Text(detail).font(.hub.rowContext).foregroundStyle(.secondary).lineLimit(2)
                    .multilineTextAlignment(.leading)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Spacer(minLength: 0)
            if pending > 0 {
                Text(pending, format: .number)
                    .font(.hub.meta.weight(.semibold))
                    .padding(.horizontal, Spacing.s)
                    .padding(.vertical, Spacing.xxs)
                    .background(Color.hub.statusPending.opacity(0.22), in: Capsule())
                    .foregroundStyle(Color.hub.statusPendingText)
                    .accessibilityLabel(ChatCopy.text("chat.card.title \(pending)"))
            }
        }
        .padding(.vertical, Spacing.xs)
        .accessibilityElement(children: .combine)
    }
}
