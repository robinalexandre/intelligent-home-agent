import SwiftUI

#if canImport(UIKit)
    import UIKit

    /// The share sheet's screen on iOS (ARCHITECTURE §12): the SwiftUI sheet in the view
    /// controller the system asks for, ended through the extension context.
    final class ShareViewController: UIViewController {
        override func viewDidLoad() {
            super.viewDidLoad()
            let model = ShareModel { [weak self] sent in self?.end(sent: sent) }
            let host = UIHostingController(rootView: ShareComposeView(model: model))
            addChild(host)
            host.view.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(host.view)
            NSLayoutConstraint.activate([
                host.view.topAnchor.constraint(equalTo: view.topAnchor),
                host.view.bottomAnchor.constraint(equalTo: view.bottomAnchor),
                host.view.leadingAnchor.constraint(equalTo: view.leadingAnchor),
                host.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            ])
            host.didMove(toParent: self)
            let inputs = extensionContext?.inputItems ?? []
            Task { await model.load(inputs) }
        }

        private func end(sent: Bool) {
            if sent {
                extensionContext?.completeRequest(returningItems: nil)
            } else {
                extensionContext?.cancelRequest(withError: CocoaError(.userCancelled))
            }
        }
    }
#else
    import AppKit

    /// The share sheet's screen on the Mac: the same SwiftUI sheet in the view controller the
    /// system asks for.
    final class ShareViewController: NSViewController {
        override func loadView() {
            let model = ShareModel { [weak self] sent in self?.end(sent: sent) }
            view = NSHostingView(rootView: ShareComposeView(model: model))
            preferredContentSize = NSSize(width: 460, height: 380)
            let inputs = extensionContext?.inputItems ?? []
            Task { await model.load(inputs) }
        }

        private func end(sent: Bool) {
            if sent {
                extensionContext?.completeRequest(returningItems: nil)
            } else {
                extensionContext?.cancelRequest(withError: CocoaError(.userCancelled))
            }
        }
    }
#endif
