import SwiftUI
import UIKit

/// Where a tab sits when the system moved it under "Autre" (DESIGN §3.1), and the way back to
/// that list.
@MainActor @Observable
final class MoreLink {
    /// The tab is shown under "Autre": its own bar leads, with Back to the list.
    var isUnderMore = false
    /// The list's title, as the system names it ("Autre").
    var listTitle = ""
    @ObservationIgnored weak var more: UINavigationController?

    func backToList() {
        more?.popToRootViewController(animated: true)
    }
}

/// One navigation bar for a tab the system moved under "Autre".
///
/// With more tabs than the bar holds, the system lists the last ones under its own "Autre" tab
/// and pushes the chosen one onto that list's navigation controller, whose bar then stacks above
/// the tab's own (`AdaptivePanes`): two bars, two Back buttons once the tab pushes a screen. So
/// while the tab is shown there, the list controller's bar steps aside and the tab's root offers
/// the Back to the list in its own bar (`MoreBackButton`); going back to the list brings its bar
/// back. Placed on the tab and on its root, the probe follows the tab appearing, a screen pushed
/// or popped however it was (a path or a `NavigationLink`), and the way back to the list. A tab
/// in the bar itself is left alone.
///
/// The system never reports a tab chosen from that list as the `TabView`'s selection, so the
/// router would keep naming the tab shown before and push what this tab opens onto that one,
/// out of sight. `shown` runs each time the tab appears there, for the shell to say which tab
/// is on screen.
struct MoreBarProbe: UIViewControllerRepresentable {
    let link: MoreLink
    var shown: @MainActor () -> Void = {}

    func makeUIViewController(context: Context) -> ProbeController {
        ProbeController(link: link, shown: shown)
    }

    func updateUIViewController(_ controller: ProbeController, context: Context) {
        controller.shown = shown
    }

    final class ProbeController: UIViewController {
        private let link: MoreLink
        var shown: @MainActor () -> Void

        init(link: MoreLink, shown: @escaping @MainActor () -> Void) {
            self.link = link
            self.shown = shown
            super.init(nibName: nil, bundle: nil)
        }

        @available(*, unavailable)
        required init?(coder: NSCoder) { fatalError("init(coder:) is not used") }

        override func loadView() {
            view = UIView()
            view.isUserInteractionEnabled = false
            view.isAccessibilityElement = false
        }

        override func viewWillAppear(_ animated: Bool) {
            super.viewWillAppear(animated)
            follow(animated: animated)
        }

        override func viewDidAppear(_ animated: Bool) {
            super.viewDidAppear(animated)
            follow(animated: false)
            if link.isUnderMore { shown() }
        }

        override func viewWillDisappear(_ animated: Bool) {
            super.viewWillDisappear(animated)
            follow(animated: animated)
        }

        private func follow(animated: Bool) {
            let ancestors = Array(sequence(first: self as UIViewController, next: \.parent))
            guard
                let more = ancestors.compactMap({ $0 as? UINavigationController })
                    .first(where: { $0 === $0.tabBarController?.moreNavigationController }),
                let tab = ancestors.first(where: { $0.parent === more })
            else {
                if link.isUnderMore { link.isUnderMore = false }
                return
            }
            // Back to the "Autre" list (its Back, or a tap on its tab): the list's bar shows.
            let shown = more.topViewController === tab
            if more.isNavigationBarHidden != shown {
                more.setNavigationBarHidden(shown, animated: animated)
            }
            // The list's edge swipe stays at the tab's root only: above it, the tab's own pops.
            let pushed = shown && (Self.firstNavigation(below: tab)?.viewControllers.count ?? 0) > 1
            more.interactivePopGestureRecognizer?.isEnabled = !pushed
            link.more = more
            let title = more.viewControllers.first?.navigationItem.title ?? more.viewControllers.first?.title ?? ""
            if link.listTitle != title { link.listTitle = title }
            if link.isUnderMore != shown { link.isUnderMore = shown }
        }

        /// The tab's own stack: the first navigation controller under the tab's controller.
        private static func firstNavigation(below controller: UIViewController) -> UINavigationController? {
            var queue = controller.children
            while !queue.isEmpty {
                let next = queue.removeFirst()
                if let navigation = next as? UINavigationController { return navigation }
                queue += next.children
            }
            return nil
        }
    }
}

/// The tab root's Back to the "Autre" list, in the place and with the name of the system's own.
struct MoreBackButton: ToolbarContent {
    let link: MoreLink

    var body: some ToolbarContent {
        if link.isUnderMore {
            ToolbarItem(placement: .topBarLeading) {
                Button {
                    link.backToList()
                } label: {
                    Label(link.listTitle, systemImage: "chevron.backward")
                        .labelStyle(.iconOnly)
                }
                .tint(.primary)
                .accessibilityIdentifier("BackButton")
            }
        }
    }
}
