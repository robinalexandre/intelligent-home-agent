import Foundation
import HubCore
import HubIntents

#if os(iOS)
    import UIKit

    /// The callbacks only an application delegate receives: the APNs token and silent pushes.
    /// They extend the shell's delegate (quick actions), since an app has a single one.
    extension LineupAppDelegate {
        @objc func application(
            _ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
        ) -> Bool {
            NotificationCenterRelay.shared.install()
            return true
        }

        @objc func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
            NotificationCenterRelay.shared.didRegister(deviceToken: deviceToken)
        }

        @objc func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: any Error) {
            NotificationCenterRelay.shared.didFailToRegister(error)
        }

        @objc func application(
            _ application: UIApplication, didReceiveRemoteNotification userInfo: [AnyHashable: Any]
        ) async -> UIBackgroundFetchResult {
            let relayHub = NotificationActionContext.pairedRelayHub()
            // The hub asking where the iPhone is: answered within this wake-up, nothing else done.
            if let request = LocateRequest(userInfo: userInfo, pairedRelayHub: relayHub) {
                await SilentPushInbox.shared.locate(request)
                return .newData
            }
            guard let refresh = SilentRefresh(userInfo: userInfo, pairedRelayHub: relayHub) else { return .noData }
            await SilentPushInbox.shared.receive(refresh)
            return refresh.changed.isEmpty ? .noData : .newData
        }
    }

#elseif os(macOS)
    import AppKit

    /// The callbacks only an application delegate receives on the Mac: the APNs token and
    /// silent pushes. `LineupApp` adopts it with `@NSApplicationDelegateAdaptor`.
    final class NotificationsAppDelegate: NSObject, NSApplicationDelegate {
        func applicationWillFinishLaunching(_ notification: Notification) {
            NotificationCenterRelay.shared.install()
        }

        func application(_ application: NSApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
            NotificationCenterRelay.shared.didRegister(deviceToken: deviceToken)
        }

        func application(_ application: NSApplication, didFailToRegisterForRemoteNotificationsWithError error: any Error) {
            NotificationCenterRelay.shared.didFailToRegister(error)
        }

        func application(_ application: NSApplication, didReceiveRemoteNotification userInfo: [String: Any]) {
            let relayHub = NotificationActionContext.pairedRelayHub()
            // A Mac does not tell the hub where it is: the hub's request for a position is ignored.
            if LocateRequest(userInfo: userInfo, pairedRelayHub: relayHub) != nil { return }
            guard let refresh = SilentRefresh(userInfo: userInfo, pairedRelayHub: relayHub) else { return }
            Task { await SilentPushInbox.shared.receive(refresh) }
        }
    }
#endif

/// Silent pushes that arrive before the model is up wait here, then go to `Notifications`.
@MainActor
final class SilentPushInbox {
    static let shared = SilentPushInbox()

    private weak var notifications: Notifications?
    private var pending: [SilentRefresh] = []

    func attach(_ notifications: Notifications) {
        self.notifications = notifications
        let waiting = pending
        pending = []
        Task { for refresh in waiting { await notifications.apply(refresh) } }
    }

    func receive(_ refresh: SilentRefresh) async {
        if let notifications {
            await notifications.apply(refresh)
        } else {
            pending.append(refresh)
        }
    }

    /// The hub's request for a position: answered only while this wake-up lasts, so the app
    /// coming up in the background is given a few seconds, never queued for later.
    func locate(_ request: LocateRequest) async {
        for _ in 0..<50 where notifications == nil {
            try? await Task.sleep(for: .milliseconds(100))
        }
        await notifications?.locate(request)
    }
}
