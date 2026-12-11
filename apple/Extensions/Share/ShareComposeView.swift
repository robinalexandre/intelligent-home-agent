import CoreGraphics
import HubCore
import HubDesign
import HubIntents
import SwiftUI

/// The sheet: what is about to go, a field for a word with it, Annuler and Envoyer.
struct ShareComposeView: View {
    @Bindable var model: ShareModel

    var body: some View {
        NavigationStack {
            content
                .navigationTitle(ShareCopy.string("share.title \(model.assistantName)"))
                #if os(iOS)
                    .navigationBarTitleDisplayMode(.inline)
                #endif
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(action: model.cancel) {
                            Label(ShareCopy.string("share.cancel"), systemImage: "xmark")
                        }
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button(action: model.submit) {
                            Label(ShareCopy.string("share.send"), systemImage: "paperplane.fill")
                        }
                        .disabled(!model.canSend)
                    }
                }
        }
        .environment(\.locale, .hub)
        #if os(macOS)
            .frame(minWidth: 440, minHeight: 360)
        #endif
    }

    private var content: some View {
        Form {
            if !model.items.isEmpty {
                Section {
                    ForEach(Array(model.items.enumerated()), id: \.offset) { _, item in
                        SharedItemRow(item: item)
                    }
                }
            } else if model.phase != .loading {
                Section {
                    Text(ShareCopy.string("share.items.none"))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                }
            }
            Section {
                TextField(ShareCopy.string("share.message.placeholder"), text: $model.message, axis: .vertical)
                    .lineLimit(1...5)
                    .disabled(!model.phase.acceptsWords)
                    .accessibilityLabel(ShareCopy.string("share.message.placeholder"))
            }
            if hasStatus {
                Section { statusLine }
            }
        }
        .formStyle(.grouped)
    }

    /// A refusal of the draft shows; "nothing to send" only greys the button.
    private var shownRefusal: ShareDraft.Refusal? {
        guard let refusal = model.refusal, refusal != .nothingToSend else { return nil }
        return refusal
    }

    private var hasStatus: Bool {
        if case .ready = model.phase { return shownRefusal != nil }
        return true
    }

    @ViewBuilder
    private var statusLine: some View {
        switch model.phase {
        case .loading:
            Label { Text(ShareCopy.string("share.loading")) } icon: { ProgressView() }
        case .sending:
            Label { Text(ShareCopy.string("share.sending")) } icon: { ProgressView() }
        case .sent:
            Label(ShareCopy.string("share.sent \(model.assistantName)"), systemImage: "checkmark.circle.fill")
                .foregroundStyle(Color.hub.statusOkText)
        case .unavailable(let words):
            Label(words, systemImage: "exclamationmark.triangle")
                .foregroundStyle(Color.hub.statusAttentionText)
        case .failed(let words):
            VStack(alignment: .leading, spacing: Spacing.s) {
                Label(words, systemImage: "exclamationmark.triangle")
                    .foregroundStyle(Color.hub.statusAttentionText)
                Button(ShareCopy.string("share.retry"), action: model.submit)
                    .disabled(!model.canSend)
            }
        case .ready:
            if let refusal = shownRefusal {
                Label(ShareCopy.refusal(refusal), systemImage: "exclamationmark.triangle")
                    .foregroundStyle(Color.hub.statusAttentionText)
            }
        }
    }
}

extension ShareModel.Phase {
    /// The field takes words until the message leaves.
    var acceptsWords: Bool {
        switch self {
        case .ready, .failed: true
        case .loading, .sending, .sent, .unavailable: false
        }
    }
}

/// One shared thing: a picture with its name, a file with its symbol, a link's host, a text's
/// first lines.
private struct SharedItemRow: View {
    let item: SharedItem
    @State private var thumbnail: CGImage?

    var body: some View {
        HStack(spacing: Spacing.m) {
            if let thumbnail {
                Image(decorative: thumbnail, scale: 1)
                    .resizable()
                    .scaledToFill()
                    .frame(width: 56, height: 56)
                    .clipShape(RoundedRectangle(cornerRadius: Radius.thumbnail))
            } else {
                Image(systemName: ShareCopy.symbol(for: item))
                    .font(.title2)
                    .foregroundStyle(Color.hub.tint)
                    .frame(width: 56, height: 56)
            }
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(item.label)
                    .font(.hub.rowTitle)
                    .lineLimit(2)
                if let detail {
                    Text(detail)
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                        .lineLimit(3)
                }
            }
        }
        .accessibilityElement(children: .combine)
        .task(id: item) {
            guard case .file(_, _, let data) = item, item.isImage else { return }
            thumbnail = ShareImage.thumbnail(data, maxPixelSize: 168)
        }
    }

    private var detail: String? {
        switch item {
        case .link(let url): url.absoluteString
        case .text(let words): words.count > item.label.count ? words : nil
        case .file(_, _, let data): ByteCountFormatter.string(fromByteCount: Int64(data.count), countStyle: .file)
        }
    }
}
