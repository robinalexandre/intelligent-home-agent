import HubAPI
import HubCore
import HubDesign
import SwiftUI

#if os(iOS)
import UIKit
#else
import AppKit
#endif

/// Runs the Dev actions the way DESIGN §4.4 asks: a reversible write behind a 5 s undo toast,
/// a host action right after its dialog, a failure as "Échec de l'envoi · Réessayer".
@MainActor
struct DevActions {
    let store: DevStore
    let toasts: ToastCenter
    let router: Router
    let openURL: OpenURLAction

    /// Applies the write now, sends it when the toast expires, drops it on "Annuler"
    /// (`undone` runs then).
    func undoable(
        _ message: String, symbol: String, undone: (@MainActor () -> Void)? = nil,
        _ make: @escaping @MainActor () -> DevWrite
    ) {
        let write = make()
        toasts.show(ToastItem(
            message, symbol: symbol,
            action: {
                write.revert()
                undone?()
            },
            onExpire: { send(write, retry: make, silent: false) }))
    }

    /// Sends a write that needs no toast (marking read). `silent`: a write the app made by
    /// itself, whose failure is not worth a toast (the automatic mark-read of a detail).
    func quietly(silent: Bool = false, _ make: @escaping @MainActor () -> DevWrite) {
        send(make(), retry: nil, silent: silent)
    }

    private func send(_ write: DevWrite, retry: (@MainActor () -> DevWrite)?, silent: Bool) {
        let again: (@MainActor () -> Void)?
        if let retry {
            again = { send(retry(), retry: retry, silent: false) }
        } else {
            again = nil
        }
        Task { @MainActor in
            do throws(APIError) {
                _ = try await write.commit()
            } catch {
                write.revert()
                if !silent { failed(error, retry: again) }
            }
        }
    }

    /// Leaves the detail of an item the user's own action removes (Ne plus suivre, Suivre cette
    /// PR), so it never falls on the "Introuvable" state: the Mac clears the list's selection,
    /// the iPhone pops the detail with `pop`. Gives back what puts the Mac's selection back on
    /// "Annuler".
    func leave(_ route: Route, pop: (() -> Void)?) -> (@MainActor () -> Void)? {
        #if os(macOS)
        guard router.detail == route else { return nil }
        router.closeDevDetail(route)
        return { [router] in router.devSelection.wrappedValue = route }
        #else
        pop?()
        return nil
        #endif
    }

    /// A host action (merge, approve, rerun) after its confirmation dialog: no undo, a success
    /// toast, the error copy on failure.
    func host(_ success: String, symbol: String, _ action: @escaping @MainActor () async throws(APIError) -> Void) async -> Bool {
        do throws(APIError) {
            try await action()
            toasts.show(ToastItem(success, symbol: symbol, symbolColor: .hub.statusOk))
            return true
        } catch {
            failed(error, retry: nil)
            return false
        }
    }

    /// An action in a PR's conversation (react, ready or draft, close, reopen), after its
    /// dialog when it has one: as `host`, but a push since the head shown says so plainly.
    @discardableResult
    func onConversation(
        _ success: String, symbol: String, _ action: @escaping @MainActor () async throws(APIError) -> Void
    ) async -> Bool {
        do throws(APIError) {
            try await action()
            toasts.show(ToastItem(success, symbol: symbol, symbolColor: .hub.statusOk))
            return true
        } catch {
            if DevStore.isHeadMoved(error) {
                toasts.show(ToastItem(
                    DevCopy.string("dev.conversation.head_moved"), symbol: "arrow.triangle.2.circlepath",
                    symbolColor: .hub.statusAttention, duration: 8))
            } else {
                failed(error, retry: nil)
            }
            return false
        }
    }

    func failed(_ error: APIError, retry: (@MainActor () -> Void)?) {
        let message: String =
            switch error {
            case .offline, .timedOut, .transport: CommonCopy.unavailableOffline
            case .server, .cancelled, .decoding, .encoding, .notPaired: CommonCopy.sendFailed
            default: ErrorCopy.message(for: DevErrors.errorCase(error, dataFrom: store.state.fetchedAt))
            }
        // GitHub's refusal is the answer, not a glitch: its reason shows, with nothing to retry.
        if case .hostRefused = error {
            toasts.show(ToastItem(message, symbol: "hand.raised.fill", symbolColor: .hub.statusAttention, duration: 8))
            return
        }
        toasts.show(ToastItem(
            message, symbol: "exclamationmark.triangle.fill", symbolColor: .hub.statusAttention,
            actionTitle: CommonCopy.retry, duration: 6, action: retry))
    }

    // MARK: Leaving the app

    func open(_ url: URL?) {
        guard let url, url.scheme?.lowercased() == "https" else { return }
        openURL(url)
    }

    func copy(_ text: String, toast: String) {
        DevPasteboard.copy(text)
        toasts.show(ToastItem(toast, symbol: "doc.on.doc"))
    }
}

/// The router calls of the Dev screens, in one place: the A7 shell changes how the Mac's detail
/// column is held (`detailPath`, `open(_:)`), and only these lines follow it.
extension Router {
    /// The Mac list's selection: the detail column.
    var devSelection: Binding<Route?> {
        Binding { self.detail } set: { self.showDetail($0) }
    }

    func closeDevDetail(_ route: Route) {
        if detail == route { showDetail(nil) }
    }

    /// Shows `new` where `old` was: the Mac's detail column, or the iPhone's pushed screen.
    func replaceDevDetail(_ old: Route, with new: Route) {
        switch layout {
        case .columns:
            showDetail(new)
        case .tabs:
            if stack.last == old {
                stack[stack.count - 1] = new
            } else {
                open(new)
            }
        }
    }
}

#if os(iOS)
/// Where a Dev item puts its main action and its menu on iPhone (DESIGN §19.4): the bottom bar
/// on one pane; the top bar in the detail pane beside a list (the open Duo in landscape), where
/// the floating tab bar would cover a bottom bar.
enum DevBar {
    static func placement(besideList: Bool) -> ToolbarItemPlacement {
        besideList ? .topBarTrailing : .bottomBar
    }
}
#endif

enum DevPasteboard {
    @MainActor
    static func copy(_ text: String) {
        #if os(iOS)
        UIPasteboard.general.string = text
        #else
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
        #endif
    }
}

enum DevErrors {
    /// The case of DESIGN §10 a failed Dev request shows.
    static func errorCase(_ error: APIError, dataFrom: Date?) -> ErrorCase {
        switch error {
        case .unauthorized, .notPaired: .unauthorized
        case .notFound: .notFound
        case .runsByItself: .runsByItself
        case .hostUnreachable: .hostUnreachable
        case .hostRefused(let detail): .hostRefused(detail: detail)
        case .nameTaken: .nameTaken
        case .changedElsewhere: .changedElsewhere
        case .tooLarge: .tooLarge
        case .invalid(let field, let detail): .invalid(field: field, detail: detail)
        case .rateLimited: .rateLimited
        case .upstream: .upstream(dataFrom: dataFrom)
        case .offline: .offline
        case .timedOut, .server, .transport: .server(lastSync: dataFrom)
        case .disabled, .badRequest, .forbidden, .gap, .decoding, .encoding, .cancelled: .unknown
        }
    }
}
