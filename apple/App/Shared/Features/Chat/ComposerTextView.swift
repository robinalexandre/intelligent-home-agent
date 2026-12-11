#if os(iOS)
import SwiftUI
import UIKit

/// The composer's field on iPhone and iPad. SwiftUI's `TextField` only offers Paste for text;
/// this one hands over the files the clipboard holds and leaves text to the system.
struct ComposerTextView: UIViewRepresentable {
    static let maxLines: CGFloat = 6

    @Binding var text: String
    @Binding var isFocused: Bool
    let label: String
    let onSend: @MainActor () -> Void
    let onPaste: @MainActor ([NSItemProvider]) -> Void

    func makeUIView(context: Context) -> PastingTextView {
        let view = PastingTextView()
        view.delegate = context.coordinator
        view.font = .preferredFont(forTextStyle: .body)
        view.adjustsFontForContentSizeCategory = true
        view.backgroundColor = .clear
        view.textContainerInset = .zero
        view.textContainer.lineFragmentPadding = 0
        view.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        view.accessibilityIdentifier = "ChatComposer"
        return view
    }

    func updateUIView(_ view: PastingTextView, context: Context) {
        context.coordinator.parent = self
        view.onSend = onSend
        view.onPaste = onPaste
        view.accessibilityLabel = label
        if view.text != text { view.text = text }
        guard isFocused != view.isFirstResponder else { return }
        // Changing the focus during an update would write the binding back in the middle of it.
        Task { @MainActor in
            let wanted = context.coordinator.parent.isFocused
            if wanted, !view.isFirstResponder {
                view.becomeFirstResponder()
            } else if !wanted, view.isFirstResponder {
                view.resignFirstResponder()
            }
        }
    }

    func sizeThatFits(_ proposal: ProposedViewSize, uiView: PastingTextView, context: Context) -> CGSize? {
        guard let width = proposal.width, width.isFinite, width > 0 else { return nil }
        let fitted = uiView.sizeThatFits(CGSize(width: width, height: .greatestFiniteMagnitude)).height
        let line = uiView.font?.lineHeight ?? 0
        return CGSize(width: width, height: min(fitted, ceil(line * Self.maxLines)))
    }

    func makeCoordinator() -> Coordinator { Coordinator(parent: self) }

    @MainActor
    final class Coordinator: NSObject, UITextViewDelegate {
        var parent: ComposerTextView

        init(parent: ComposerTextView) {
            self.parent = parent
        }

        func textViewDidChange(_ textView: UITextView) {
            parent.text = textView.text
        }

        func textViewDidBeginEditing(_ textView: UITextView) {
            parent.isFocused = true
        }

        func textViewDidEndEditing(_ textView: UITextView) {
            parent.isFocused = false
        }
    }
}

final class PastingTextView: UITextView {
    var onSend: @MainActor () -> Void = {}
    var onPaste: @MainActor ([NSItemProvider]) -> Void = { _ in }

    override func canPerformAction(_ action: Selector, withSender sender: Any?) -> Bool {
        if action == #selector(UIResponderStandardEditActions.paste(_:)),
            UIPasteboard.general.itemProviders.contains(where: { $0.pastedFileType != nil })
        {
            return true
        }
        return super.canPerformAction(action, withSender: sender)
    }

    override func paste(_ sender: Any?) {
        let files = UIPasteboard.general.itemProviders.filter { $0.pastedFileType != nil }
        if files.isEmpty {
            super.paste(sender)
        } else {
            onPaste(files)
        }
    }

    /// Return sends on a hardware keyboard, unless it ends a word being composed.
    override var keyCommands: [UIKeyCommand]? {
        guard markedTextRange == nil else { return super.keyCommands }
        let send = UIKeyCommand(input: "\r", modifierFlags: [], action: #selector(sendMessage))
        send.wantsPriorityOverSystemBehavior = true
        return (super.keyCommands ?? []) + [send]
    }

    @objc private func sendMessage() {
        onSend()
    }
}
#endif
