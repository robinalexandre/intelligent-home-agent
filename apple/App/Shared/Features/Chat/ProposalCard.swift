import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// The card of what waits for the user's go (API §20.5), as a native poll: one checkbox per
/// action with the whole line of what it will do, then "Accepter la sélection", "Tout accepter"
/// and "Refuser". Words typed in the chat never run anything: only these buttons do. An email to
/// send has its own Envoyer, never part of a selection.
struct ProposalCard: View {
    let message: ChatMessage
    @Environment(ChatStore.self) private var store
    @Environment(ToastCenter.self) private var toasts

    var body: some View {
        ProposalPoll(
            items: message.items, isBusy: store.answering.contains(message.id),
            approve: { items in await report(store.approve(items, on: message)) },
            decline: { items in await report(store.decline(items, on: message)) },
            cancel: { item in await report(store.cancelSend(item, on: message)) },
            wasCancelled: { item in store.cancelledSends.contains(ChatStore.sendKey(card: message.id, number: item.number)) })
    }

    private func report(_ answer: ChatStore.CancelAnswer) {
        switch answer {
        case .cancelled:
            toasts.show(ToastItem(ChatCopy.string("chat.email.cancelled"), symbol: "arrow.uturn.backward", symbolColor: .hub.statusOk))
        case .tooLate:
            toasts.show(ToastItem(ChatCopy.string("chat.email.too_late"), symbol: "paperplane.fill", duration: 4))
        case .failed(let error):
            toasts.show(ToastItem(ChatCopy.failure(error), symbol: "exclamationmark.circle.fill", symbolColor: .hub.statusAttention, duration: 4))
        }
    }

    private func report(_ answer: ChatStore.Answer) {
        switch answer {
        case .sent: break
        case .changed: toasts.show(ToastItem(ChatCopy.string("chat.card.changed"), symbol: "arrow.triangle.2.circlepath", duration: 4))
        case .failed(let error):
            toasts.show(ToastItem(ChatCopy.failure(error), symbol: "exclamationmark.circle.fill", symbolColor: .hub.statusAttention, duration: 4))
        }
    }
}

/// The poll itself, for a card of the thread and for what waits in another chat.
struct ProposalPoll: View {
    let items: [ChatItem]
    var isBusy = false
    let approve: @MainActor ([ChatItem]) async -> Void
    let decline: @MainActor ([ChatItem]) async -> Void
    /// Cancels an email held after its tap; `nil` where nothing can be cancelled from here.
    var cancel: (@MainActor (ChatItem) async -> Void)?
    var wasCancelled: @MainActor (ChatItem) -> Bool = { _ in false }
    @State private var selected: Set<Int> = []
    @State private var confirming: [ChatItem]?

    /// Everything that waits, emails included.
    private var waiting: [ChatItem] { items.filter { $0.status == .pending } }
    /// What the checkboxes and "Tout accepter" may approve: never an email, which has its own tap.
    private var pending: [ChatItem] { waiting.filter { !$0.sendsEmail } }
    private var chosen: [ChatItem] { pending.filter { selected.contains($0.number) } }
    private var emailsWaiting: Bool { waiting.contains(where: \.sendsEmail) }
    /// The strongest warning among what waits.
    private var read: ChatRead {
        if waiting.contains(where: { $0.read == .hostile }) { return .hostile }
        return waiting.contains(where: { $0.read == .others }) ? .others : .none
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            header
            if read != .none { ReadWarning(read: read) }
            VStack(spacing: 0) {
                ForEach(items) { item in
                    if item.sendsEmail {
                        EmailProposalRow(
                            item: item, wasCancelled: wasCancelled(item),
                            send: { Task { await approve([item]) } },
                            decline: { Task { await decline([item]) } },
                            cancel: cancel.map { cancel in { Task { await cancel(item) } } })
                    } else {
                        ProposalRow(item: item, isOn: binding(for: item))
                    }
                    if item.id != items.last?.id { Divider().padding(.leading, item.sendsEmail ? 0 : HubSize.touchTarget) }
                }
            }
            if waiting.isEmpty {
                if !items.contains(where: \.isSending) {
                    Label(ChatCopy.string("chat.card.done"), systemImage: "checkmark.circle")
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                }
            } else if !pending.isEmpty {
                if emailsWaiting {
                    Label(ChatCopy.string("chat.email.own_tap"), systemImage: "envelope.badge")
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                }
                buttons
            }
        }
        .padding(Spacing.cardPadding)
        .background(Color.hubSecondaryGroupedBackground, in: RoundedRectangle(cornerRadius: Radius.card, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Radius.card, style: .continuous)
                .strokeBorder(read == .hostile ? Color.hub.statusAttention.opacity(0.7) : Color.primary.opacity(0.08), lineWidth: read == .hostile ? 1.5 : 1)
        }
        .disabled(isBusy)
        .sensoryFeedback(.selection, trigger: selected)
        .sensoryFeedback(.warning, trigger: confirming != nil) { _, shown in shown && read == .hostile }
        .confirmationDialog(
            ChatCopy.text("chat.card.confirm \(confirming?.count ?? 0)"),
            isPresented: Binding { confirming != nil } set: { if !$0 { confirming = nil } },
            titleVisibility: .visible
        ) {
            Button(ChatCopy.string("chat.card.confirm.accept")) {
                guard let items = confirming else { return }
                confirming = nil
                selected = []
                Task { await approve(items) }
            }
            Button(CommonCopy.cancel, role: .cancel) { confirming = nil }
        } message: {
            Text(read == .hostile ? ChatCopy.string("chat.card.warning.hostile") : ChatCopy.string("chat.card.confirm.message"))
        }
        .accessibilityElement(children: .contain)
    }

    private var header: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            Image(systemName: waiting.isEmpty ? "checklist.checked" : "hand.raised.fill")
                .foregroundStyle(waiting.isEmpty ? Color.secondary : Color.hub.statusPending)
                .accessibilityHidden(true)
            Text(waiting.isEmpty ? ChatCopy.string("chat.card.title.done") : ChatCopy.text("chat.card.title \(waiting.count)"))
                .font(.hub.cardTitle)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: Spacing.s)
            if pending.count > 1 {
                Button(chosen.count == pending.count ? ChatCopy.string("chat.card.unselect") : ChatCopy.string("chat.card.select")) {
                    withAnimation(HubMotion.spring) {
                        selected = chosen.count == pending.count ? [] : Set(pending.map(\.number))
                    }
                }
                .buttonStyle(.borderless)
                .font(.hub.footnote)
            }
        }
    }

    @ViewBuilder private var buttons: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: Spacing.s) { buttonSet }
            VStack(alignment: .leading, spacing: Spacing.s) { buttonSet }
        }
        .controlSize(.large)
    }

    @ViewBuilder private var buttonSet: some View {
        if chosen.isEmpty {
            Button(ChatCopy.string("chat.card.approve_all")) { confirming = pending }
                .buttonStyle(.borderedProminent)
            Button(ChatCopy.string("chat.card.decline_all"), role: .destructive) {
                Task { await decline(pending) }
            }
            .buttonStyle(.bordered)
        } else {
            Button(ChatCopy.text("chat.card.approve_selected \(chosen.count)")) { confirming = chosen }
                .buttonStyle(.borderedProminent)
            if chosen.count < pending.count {
                Button(ChatCopy.string("chat.card.approve_all")) { confirming = pending }
                    .buttonStyle(.bordered)
            }
            Button(ChatCopy.text("chat.card.decline_selected \(chosen.count)"), role: .destructive) {
                let items = chosen
                selected = []
                Task { await decline(items) }
            }
            .buttonStyle(.bordered)
        }
    }

    private func binding(for item: ChatItem) -> Binding<Bool> {
        Binding {
            selected.contains(item.number)
        } set: { on in
            if on { selected.insert(item.number) } else { selected.remove(item.number) }
        }
    }
}

/// One action: a checkbox while it waits, then its state with a symbol and a word.
private struct ProposalRow: View {
    let item: ChatItem
    @Binding var isOn: Bool

    var body: some View {
        if item.status == .pending {
            Toggle(isOn: $isOn) { label }
                .toggleStyle(CheckboxRowStyle())
        } else {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                Image(systemName: symbol)
                    .foregroundStyle(color)
                    .frame(width: HubSize.touchTarget - Spacing.m)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    label
                    Text(ChatCopy.status(item.status))
                        .font(.hub.meta.weight(.semibold))
                        .foregroundStyle(item.status == .failed ? Color.hub.statusAttentionText : .secondary)
                }
            }
            .padding(.vertical, Spacing.s)
            .frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityElement(children: .combine)
        }
    }

    private var label: some View {
        VStack(alignment: .leading, spacing: Spacing.xxs) {
            Text(item.summary)
                .font(.hub.body)
                .foregroundStyle(item.status.isFinal && item.status != .done ? .secondary : .primary)
                .strikethrough(item.status == .declined || item.status == .expired, color: .secondary)
                .fixedSize(horizontal: false, vertical: true)
            if let note = item.note, !note.isEmpty {
                Text(note).font(.hub.rowContext).foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var symbol: String {
        switch item.status {
        case .running: "arrow.triangle.2.circlepath"
        case .done: "checkmark.circle.fill"
        case .failed: "exclamationmark.circle.fill"
        case .declined: "xmark.circle"
        case .expired: "clock.badge.xmark"
        case .pending, .unknown: "circle"
        }
    }

    private var color: Color {
        switch item.status {
        case .running: .hub.statusPending
        case .done: .hub.statusOk
        case .failed: .hub.statusAttention
        default: .secondary
        }
    }
}

/// A checkbox on the leading edge, the whole row as its 44 pt target.
struct CheckboxRowStyle: ToggleStyle {
    func makeBody(configuration: Configuration) -> some View {
        Button {
            configuration.isOn.toggle()
        } label: {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                Image(systemName: configuration.isOn ? "checkmark.circle.fill" : "circle")
                    .font(.title3)
                    .foregroundStyle(configuration.isOn ? Color.hub.tint : Color.secondary)
                    .contentTransition(.symbolEffect(.replace))
                    .frame(width: HubSize.touchTarget - Spacing.m)
                configuration.label
            }
            .padding(.vertical, Spacing.s)
            .frame(maxWidth: .infinity, minHeight: HubSize.touchTarget, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityRepresentation {
            Toggle(isOn: configuration.$isOn) { configuration.label }
        }
    }
}

/// What the request had read: a quiet note for others' words, a strong one for words aimed at
/// an assistant.
private struct ReadWarning: View {
    let read: ChatRead

    var body: some View {
        HStack(alignment: .top, spacing: Spacing.s) {
            Image(systemName: read == .hostile ? "exclamationmark.triangle.fill" : "envelope.badge")
                .foregroundStyle(read == .hostile ? Color.hub.statusAttention : Color.hub.statusPendingText)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                if read == .hostile {
                    Text(ChatCopy.string("chat.card.warning.hostile.title"))
                        .font(.hub.footnote.weight(.semibold))
                        .foregroundStyle(Color.hub.statusAttentionText)
                }
                Text(ChatCopy.string(read == .hostile ? "chat.card.warning.hostile" : "chat.card.warning.others"))
                    .font(.hub.footnote)
                    .foregroundStyle(read == .hostile ? Color.primary : Color.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(Spacing.m)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            (read == .hostile ? Color.hub.statusAttention : Color.hub.statusPending).opacity(0.12),
            in: RoundedRectangle(cornerRadius: Radius.control, style: .continuous))
        .accessibilityElement(children: .combine)
    }
}

/// A question to tap (API §20.6): one answer sends at once; several are ticked, then sent.
struct ChoiceCard: View {
    let message: ChatMessage
    @Environment(ChatStore.self) private var store
    @Environment(ToastCenter.self) private var toasts
    @State private var ticked: Set<String> = []

    var body: some View {
        if let choice = message.choice {
            let answered = choice.answered ?? store.picked[choice.id]
            VStack(alignment: .leading, spacing: Spacing.m) {
                MarkdownText(choice.question)
                    .font(.hub.body)
                if let answered {
                    Label(ChatCopy.text("chat.choice.answered \(answered.joined(separator: ", "))"), systemImage: "checkmark.circle.fill")
                        .font(.hub.footnote)
                        .foregroundStyle(Color.hub.statusOkText)
                } else if choice.multiple {
                    VStack(spacing: 0) {
                        ForEach(choice.options, id: \.self) { option in
                            Toggle(isOn: Binding { ticked.contains(option) } set: { on in
                                if on { ticked.insert(option) } else { ticked.remove(option) }
                            }) { Text(option).frame(maxWidth: .infinity, alignment: .leading) }
                            .toggleStyle(CheckboxRowStyle())
                        }
                    }
                    Button(ChatCopy.string("chat.choice.send")) { send(choice, Array(ticked)) }
                        .buttonStyle(.borderedProminent)
                        .disabled(ticked.isEmpty)
                } else {
                    FlowLayout(spacing: Spacing.s, lineSpacing: Spacing.s) {
                        ForEach(choice.options, id: \.self) { option in
                            Button(option) { send(choice, [option]) }
                                .buttonStyle(.bordered)
                                .controlSize(.large)
                        }
                    }
                }
                if let elsewhere = choice.threadLabel {
                    Text(ChatCopy.text("chat.choice.elsewhere \(elsewhere)"))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(Spacing.cardPadding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.hubSecondaryGroupedBackground, in: RoundedRectangle(cornerRadius: Radius.card, style: .continuous))
            .sensoryFeedback(.selection, trigger: ticked)
        }
    }

    private func send(_ choice: ChatChoice, _ selected: [String]) {
        let ordered = choice.options.filter(selected.contains)
        Task {
            switch await store.choose(choice, ordered) {
            case .sent: break
            case .changed: toasts.show(ToastItem(ChatCopy.string("chat.card.changed"), duration: 4))
            case .failed(let error): toasts.show(ToastItem(ChatCopy.failure(error), symbol: "exclamationmark.circle.fill", duration: 4))
            }
        }
    }
}
