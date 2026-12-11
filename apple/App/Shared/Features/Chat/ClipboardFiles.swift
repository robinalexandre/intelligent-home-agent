import Foundation
import HubCore
import SwiftUI
import UniformTypeIdentifiers

#if os(iOS)
extension NSItemProvider {
    /// The type to attach to a message, `nil` when this is text to paste.
    var pastedFileType: UTType? {
        PastedFile.type(of: registeredTypeIdentifiers, name: suggestedName)
    }

    /// Reads the file now, while the paste gives access to it, and hands it over.
    func loadPastedFile(_ type: UTType, then use: @escaping @MainActor @Sendable (Data) -> Void) {
        _ = loadDataRepresentation(forTypeIdentifier: type.identifier) { data, _ in
            guard let data else { return }
            Task { @MainActor in use(data) }
        }
    }
}
#else
import AppKit

/// The files of the Mac's clipboard: those copied in the Finder, or a copied image or document.
enum ClipboardFiles {
    case urls([URL])
    case data(Data, UTType)

    static func read(_ pasteboard: NSPasteboard) -> ClipboardFiles? {
        let urls = pasteboard.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] ?? []
        if !urls.isEmpty { return .urls(urls) }
        let identifiers = (pasteboard.types ?? []).map(\.rawValue)
        guard let type = PastedFile.type(of: identifiers, text: pasteboard.string(forType: .string)),
            let data = pasteboard.data(forType: NSPasteboard.PasteboardType(type.identifier))
        else { return nil }
        return .data(data, type)
    }
}

/// Sees ⌘V before the Edit menu, which pastes text only, while the composer's field is edited
/// or nothing is. `onPaste` answers whether it took the clipboard; text goes on to the field.
struct PasteKeyReader: NSViewRepresentable {
    let isComposing: Bool
    let onPaste: @MainActor () -> Bool

    func makeNSView(context: Context) -> ReaderView { ReaderView() }

    func updateNSView(_ view: ReaderView, context: Context) {
        view.isComposing = isComposing
        view.onPaste = onPaste
    }

    final class ReaderView: NSView {
        var isComposing = false
        var onPaste: @MainActor () -> Bool = { false }
        private var monitor: Any?

        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            if let monitor { NSEvent.removeMonitor(monitor) }
            monitor = nil
            guard window != nil else { return }
            monitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
                nonisolated(unsafe) let event = event
                let used = MainActor.assumeIsolated { self?.handle(event) ?? false }
                return used ? nil : event
            }
        }

        /// `true` when the event was used.
        func handle(_ event: NSEvent) -> Bool {
            let flags = event.modifierFlags.intersection(.deviceIndependentFlagsMask).subtracting(.capsLock)
            guard let window, event.window === window, flags == .command,
                event.charactersIgnoringModifiers?.lowercased() == "v"
            else { return false }
            let isEditing = (window.firstResponder as? NSTextView)?.isEditable == true
            return (isComposing || !isEditing) && onPaste()
        }
    }
}
#endif
