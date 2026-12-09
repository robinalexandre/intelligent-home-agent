import HubCore
import HubDesign
import SwiftUI
import UniformTypeIdentifiers

/// An email the assistant would send (`send_email_draft`), on the card of what waits for the
/// user's go: the email exactly as it will go, then its own Envoyer and Ne pas envoyer, never
/// part of a selection. After the tap, the seconds left to cancel; then what became of it.
/// Every word of the email is someone's own: plain text, never Markdown.
struct EmailProposalRow: View {
    let item: ChatItem
    /// Cancelled from this device: said so, rather than as a failure.
    var wasCancelled = false
    let send: () -> Void
    let decline: () -> Void
    let cancel: (() -> Void)?
    /// Its folded text was unfolded once on this card.
    @State private var readWhole = false

    /// Written from what others wrote with its text folded: Envoyer waits until it was unfolded.
    private var mustUnfold: Bool {
        guard let email = item.email else { return false }
        return item.read != .none && EmailPreview.folds(email) && !readWhole
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            if let email = item.email {
                EmailPreview(email: email, dimmed: item.status.isFinal && item.status != .done) { readWhole = true }
            } else {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text(item.summary)
                        .font(.hub.body)
                        .fixedSize(horizontal: false, vertical: true)
                    if item.status == .pending {
                        Label(ChatCopy.string("chat.email.unshown"), systemImage: "envelope.badge")
                            .font(.hub.footnote)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            state
        }
        .padding(.vertical, Spacing.s)
        .accessibilityElement(children: .contain)
    }

    @ViewBuilder private var state: some View {
        if item.isSending {
            SendCountdown(item: item, cancel: cancel)
        } else if item.status == .pending {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: Spacing.s) { buttons }
                    VStack(alignment: .leading, spacing: Spacing.s) { buttons }
                }
                .controlSize(.large)
                if mustUnfold {
                    Text(ChatCopy.string("chat.email.unfold_first"))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("EmailUnfoldFirst")
                }
            }
        } else {
            EmailOutcome(item: item, wasCancelled: wasCancelled)
        }
    }

    /// Envoyer only under an email drawn whole: the hub sends only what the app showed.
    @ViewBuilder private var buttons: some View {
        if item.email != nil {
            Button(action: send) {
                Label(ChatCopy.string("chat.email.send"), systemImage: "paperplane.fill")
            }
            .buttonStyle(.borderedProminent)
            .disabled(mustUnfold)
            .accessibilityIdentifier("EmailSend")
            .accessibilityHint(mustUnfold ? ChatCopy.string("chat.email.unfold_first") : "")
        }
        Button(ChatCopy.string("chat.email.dont_send"), role: .destructive, action: decline)
            .buttonStyle(.bordered)
            .accessibilityIdentifier("EmailDontSend")
    }
}

/// The email as it will go: the mailbox, who from and to (Cc and Bcc when any), the subject, the
/// start of the text and the files.
struct EmailPreview: View {
    let email: ChatEmail
    var dimmed = false
    /// Told when the folded text is unfolded.
    var onUnfold: (() -> Void)?
    @State private var expanded = false
    @Environment(\.dynamicTypeSize) private var typeSize

    /// Lines shown before "Tout afficher".
    private static let shortLines = 6

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Label(
                email.account.isEmpty ? ChatCopy.string("chat.email.title.plain") : ChatCopy.text("chat.email.title \(email.account)"),
                systemImage: "envelope"
            )
            .font(.hub.meta.weight(.semibold))
            .foregroundStyle(.secondary)
            addresses
            Text(ChatCopy.text("chat.email.recipients \(email.recipientCount)"))
                .font(.hub.meta)
                .foregroundStyle(.secondary)
            Text(email.subject.isEmpty ? " " : email.subject)
                .font(.hub.rowTitle.weight(.semibold))
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityLabel("\(ChatCopy.string("chat.email.subject")), \(email.subject)")
            if !email.preview.isEmpty { text }
            if !email.attachments.isEmpty {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    ForEach(Array(email.attachments.enumerated()), id: \.offset) { _, file in
                        AttachmentLine(file: file)
                    }
                }
            }
        }
        .foregroundStyle(dimmed ? .secondary : .primary)
        .padding(Spacing.m)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.hubGroupedBackground, in: RoundedRectangle(cornerRadius: Radius.control, style: .continuous))
        .textSelection(.enabled)
    }

    /// Every recipient, one address a line: never folded nor cut, as what the tap approves.
    private var fields: [(label: String, value: String)] {
        var list = [(ChatCopy.string("chat.email.from"), email.from), (ChatCopy.string("chat.email.to"), email.to.joined(separator: "\n"))]
        if !email.cc.isEmpty { list.append((ChatCopy.string("chat.email.cc"), email.cc.joined(separator: "\n"))) }
        if !email.bcc.isEmpty { list.append((ChatCopy.string("chat.email.bcc"), email.bcc.joined(separator: "\n"))) }
        return list
    }

    @ViewBuilder private var addresses: some View {
        if typeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                ForEach(fields, id: \.label) { field in
                    VStack(alignment: .leading, spacing: 0) {
                        Text(field.label).font(.hub.meta).foregroundStyle(.secondary)
                        Text(field.value).font(.hub.rowContext)
                    }
                    .accessibilityElement(children: .combine)
                }
            }
        } else {
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: Spacing.s, verticalSpacing: Spacing.xxs) {
                ForEach(fields, id: \.label) { field in
                    GridRow {
                        Text(field.label)
                            .font(.hub.rowContext)
                            .foregroundStyle(.secondary)
                            .gridColumnAlignment(.trailing)
                        Text(field.value)
                            .font(.hub.rowContext)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .accessibilityElement(children: .combine)
                }
            }
        }
    }

    /// Whether the text folds behind "Tout afficher".
    static func folds(_ email: ChatEmail) -> Bool {
        email.preview.split(separator: "\n", omittingEmptySubsequences: false).count > shortLines || email.preview.count > 320
    }

    private var isLong: Bool { Self.folds(email) }

    @ViewBuilder private var text: some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            Text(email.preview)
                .font(.hub.body)
                .lineLimit(expanded || !isLong ? nil : Self.shortLines)
                .fixedSize(horizontal: false, vertical: true)
            if isLong {
                Button(expanded ? ChatCopy.string("chat.email.less") : ChatCopy.string("chat.email.more")) {
                    if !expanded { onUnfold?() }
                    withAnimation(HubMotion.spring) { expanded.toggle() }
                }
                .buttonStyle(.borderless)
                .font(.hub.footnote.weight(.semibold))
                .accessibilityIdentifier("EmailMore")
            }
        }
    }
}

/// A file the email carries: its name, then its type and size.
private struct AttachmentLine: View {
    let file: ChatEmailAttachment

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            Image(systemName: FileGrid.symbol(for: file.type))
                .foregroundStyle(Color.hub.tint)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 0) {
                Text(file.name)
                    .font(.hub.rowContext)
                    .fixedSize(horizontal: false, vertical: true)
                if !details.isEmpty {
                    Text(details)
                        .font(.hub.meta)
                        .foregroundStyle(.secondary)
                }
            }
        }
        .accessibilityElement(children: .combine)
    }

    /// "Document PDF · 48 ko": the system's name for the type, else the type as sent.
    private var details: String {
        var parts: [String] = []
        if !file.type.isEmpty { parts.append(UTType(mimeType: file.type)?.localizedDescription ?? file.type) }
        if let size = file.size { parts.append(ChatCopy.fileSize(size)) }
        return parts.joined(separator: " · ")
    }
}

/// The seconds left to cancel a send, counted down, and Annuler l’envoi; then "Envoi…" until the
/// hub says what became of it.
private struct SendCountdown: View {
    let item: ChatItem
    let cancel: (() -> Void)?

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            if item.isHeld(at: context.date), let until = item.undoUntil {
                let seconds = max(1, Int(until.timeIntervalSince(context.date).rounded(.up)))
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: Spacing.m) { held(seconds) }
                    VStack(alignment: .leading, spacing: Spacing.s) { held(seconds) }
                }
            } else {
                HStack(spacing: Spacing.s) {
                    ProgressView().controlSize(.small)
                    Text(ChatCopy.string("chat.email.sending.now"))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                }
                .accessibilityElement(children: .combine)
            }
        }
    }

    @ViewBuilder private func held(_ seconds: Int) -> some View {
        Label {
            Text(ChatCopy.text("chat.email.sending \(seconds)"))
                .monospacedDigit()
                .contentTransition(.numericText(countsDown: true))
        } icon: {
            Image(systemName: "paperplane")
                .foregroundStyle(Color.hub.statusPending)
        }
        .font(.hub.rowTitle)
        .accessibilityAddTraits(.updatesFrequently)
        Spacer(minLength: 0)
        if let cancel {
            Button(action: cancel) {
                Label(ChatCopy.string("chat.email.cancel"), systemImage: "xmark.circle")
            }
            .buttonStyle(.borderedProminent)
            .tint(Color.hub.statusAttention)
            .controlSize(.large)
            .accessibilityIdentifier("EmailCancel")
        }
    }
}

/// What became of an email: sent, cancelled, not sent (with the hub's reason), or expired.
private struct EmailOutcome: View {
    let item: ChatItem
    let wasCancelled: Bool

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            Image(systemName: symbol)
                .foregroundStyle(color)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(word)
                    .font(.hub.rowTitle.weight(.semibold))
                if let note, !note.isEmpty {
                    Text(note)
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .accessibilityElement(children: .combine)
    }

    private var cancelled: Bool { wasCancelled && item.status == .failed }

    private var word: String {
        if cancelled { return ChatCopy.string("chat.email.cancelled") }
        switch item.status {
        case .done: return ChatCopy.string("chat.email.sent")
        case .expired: return ChatCopy.string("chat.email.expired")
        case .failed, .declined: return ChatCopy.string("chat.email.not_sent")
        case .pending, .running, .unknown: return ChatCopy.status(item.status)
        }
    }

    /// The hub's own words; a cancel from here is already said.
    private var note: String? { cancelled ? nil : item.note }

    private var symbol: String {
        if cancelled { return "arrow.uturn.backward.circle" }
        switch item.status {
        case .done: return "checkmark.circle.fill"
        case .failed: return "exclamationmark.circle.fill"
        case .declined: return "xmark.circle"
        case .expired: return "clock.badge.xmark"
        default: return "circle"
        }
    }

    private var color: Color {
        if cancelled { return .secondary }
        switch item.status {
        case .done: return .hub.statusOk
        case .failed: return .hub.statusAttention
        default: return .secondary
        }
    }
}
