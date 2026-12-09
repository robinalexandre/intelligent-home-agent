import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// What waits for the user's go in WhatsApp or Telegram, answered from the app as a tick in that
/// chat's poll would (API §20.5, "Another thread").
struct OtherThreadSheet: View {
    let thread: String
    @Environment(ChatStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @Environment(\.dismiss) private var dismiss
    @State private var proposals: [ChatProposal]?
    @State private var error: APIError?
    @State private var busy = false

    private var label: String {
        store.overview?.threads.first { $0.id == thread }?.label ?? thread.capitalized
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: Spacing.m) {
                    if let proposals {
                        if proposals.isEmpty {
                            EmptyState(ChatCopy.text("chat.others.empty \(label)"), symbol: "checkmark.circle")
                        } else {
                            ProposalPoll(
                                items: proposals.map(\.item),
                                isBusy: busy,
                                approve: { items in await answer(items, approve: true) },
                                decline: { items in await answer(items, approve: false) })
                            if let soonest = proposals.map(\.expiresAt).min() {
                                Text(ChatCopy.text("chat.card.expires \(RelativeAge().shortDate(soonest))"))
                                    .font(.hub.meta)
                                    .foregroundStyle(.secondary)
                            }
                            Text(ChatCopy.text("chat.others.footer \(label)"))
                                .font(.hub.footnote)
                                .foregroundStyle(.secondary)
                        }
                    } else if let error {
                        EmptyState(ChatCopy.failure(error), symbol: "exclamationmark.triangle", actionTitle: CommonCopy.retry) {
                            Task { await load() }
                        }
                    } else {
                        ProgressView().frame(maxWidth: .infinity)
                    }
                }
                .padding(Spacing.screenMargin)
                .frame(maxWidth: HubSize.readingWidth)
                .frame(maxWidth: .infinity)
            }
            .background(Color.hubGroupedBackground)
            .navigationTitle(ChatCopy.text("chat.others.title \(label)"))
            #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(CommonCopy.done) { dismiss() }
                }
            }
        }
        .task { await load() }
        .presentationDetents([.medium, .large])
        #if os(macOS)
            .frame(minWidth: 480, idealWidth: 560, minHeight: 420, idealHeight: 560)
        #endif
    }

    private func load() async {
        do {
            proposals = try await store.proposals(in: thread)
            error = nil
        } catch {
            self.error = error
        }
    }

    private func answer(_ items: [ChatItem], approve: Bool) async {
        guard let proposals else { return }
        let numbers = Set(items.map(\.number))
        busy = true
        defer { busy = false }
        switch await store.answer(proposals.filter { numbers.contains($0.number) }, approve: approve) {
        case .success:
            break
        case .failure(let error):
            toasts.show(ToastItem(ChatCopy.failure(error), symbol: "exclamationmark.circle.fill", duration: 4))
        }
        await load()
    }
}
