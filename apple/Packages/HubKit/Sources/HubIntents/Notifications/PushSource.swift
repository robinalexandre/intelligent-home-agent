import Foundation
import HubAPI
import HubCore

/// A push the push relay carried for a self-hosted hub (docs/hub-api.md §11.4): `aps`, an opaque
/// `ref` and `relay_hub`, the sending hub's relay id, which the relay sets itself.
public struct RelayedPush: Hashable, Sendable {
    public var relayHub: String
    /// The hub's notification id, for `GET /notifications/{ref}`.
    public var ref: String?
    /// From `aps.category`.
    public var kind: PushKind

    public init(relayHub: String, ref: String? = nil, kind: PushKind = .unknown) {
        self.relayHub = relayHub
        self.ref = ref
        self.kind = kind
    }

    /// `nil` when the push names no relay hub: one this app's own server sent straight to Apple.
    public init?(userInfo: [AnyHashable: Any]) {
        guard let relayHub = userInfo["relay_hub"] as? String, !relayHub.isEmpty else { return nil }
        let aps = userInfo["aps"] as? [String: Any]
        let ref = (userInfo["ref"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
        self.init(
            relayHub: relayHub, ref: ref?.isEmpty == false ? ref : nil,
            kind: (aps?["category"] as? String).flatMap(PushKind.init(rawValue:)) ?? .unknown)
    }

    /// As the paired hub's own push: `ref` is its notification id, and with no item yet it is
    /// resolved from `GET /notifications/{ref}`, like a work push.
    public var payload: PushPayload? {
        ref.map { PushPayload(notificationID: $0, kind: kind, space: NotificationCategory(kind: kind)?.space ?? .pro) }
    }
}

/// Where a push comes from, which decides whether and how it shows.
public enum PushSource: Hashable, Sendable {
    /// This app's own server, straight to Apple: the `hub` object.
    case direct(PushPayload)
    /// Through the relay, from the paired hub.
    case relayed(RelayedPush)
    /// Through the relay, from a hub this device is not paired with: never shown as sent.
    case foreign(RelayedPush)
    /// Not a hub alert (a local notification, another app's).
    case other

    /// `pairedRelayHub` is the id the paired hub gave (`KeychainStore.Pairing.relayHub`); an
    /// unpaired device or a hub that never gave one takes every relayed push as foreign.
    public init(userInfo: [AnyHashable: Any], pairedRelayHub: String?) {
        if let relayed = RelayedPush(userInfo: userInfo) {
            self = relayed.relayHub == pairedRelayHub ? .relayed(relayed) : .foreign(relayed)
        } else if let payload = PushPayload(userInfo: userInfo) {
            self = .direct(payload)
        } else {
            self = .other
        }
    }

    /// A foreign push asks the paired hub once more (`currentRelayHub`, `GET /about`): the hub
    /// may have registered with the relay again since it last told this device its id.
    public func confirmed(currentRelayHub: () async -> String?) async -> PushSource {
        guard case .foreign(let push) = self, await currentRelayHub() == push.relayHub else { return self }
        return .relayed(push)
    }

    public var payload: PushPayload? {
        switch self {
        case .direct(let payload): payload
        case .relayed(let push): push.payload
        case .foreign, .other: nil
        }
    }

    public var isForeign: Bool {
        if case .foreign = self { return true }
        return false
    }
}

/// What the Notification Service Extension shows of a push from the paired hub: the hub's text
/// for a work push (`hub.n`, no item) or a relayed one (`ref`), fetched with
/// `GET /notifications/{n}`. On any failure `text` stays `nil` and the generic text shows.
public struct PushRewrite: Hashable, Sendable {
    public var source: PushSource
    public var text: NotificationText?
    /// A work push's words show only when this device does not hide work titles.
    public var showsText = true

    public init(source: PushSource, text: NotificationText? = nil, showsText: Bool = true) {
        self.source = source
        self.text = text
        self.showsText = showsText
    }

    public static func make(
        for source: PushSource, client: any HubClientProtocol, hidesWorkTitles: () async -> Bool
    ) async -> PushRewrite {
        var rewrite = PushRewrite(source: source)
        switch source {
        case .direct(let payload) where payload.id == nil:
            rewrite.text = try? await client.send(Routes.notification(payload.notificationID))
            rewrite.showsText = await !hidesWorkTitles()
        case .relayed(let push):
            if let ref = push.ref { rewrite.text = try? await client.send(Routes.notification(ref)) }
        default:
            break
        }
        return rewrite
    }

    /// The `hub` object the notification keeps for a tap and its buttons: with the item when the
    /// text came, else the notification id alone, which a tap resolves.
    public var payload: PushPayload? {
        guard let base = source.payload else { return nil }
        return text.map(base.resolved(with:)) ?? base
    }
}

extension PushPayload {
    /// The `hub` object of a notification's `userInfo`, as the server sends it.
    public var userInfoObject: [String: String] {
        var object = ["n": notificationID]
        if !withheld {
            object["kind"] = kind.rawValue
            object["space"] = space.rawValue
        }
        if let id { object["id"] = id }
        if let url = openURL { object["url"] = url.absoluteString }
        return object
    }
}

/// The hub asking where the iPhone is now (docs/hub-api.md §15, "Asking for a position"): a silent
/// push whose request id the answer carries back in `PUT /location`. Sent straight to Apple it is
/// `hub.locate`; through the relay, a `ref` starting with `loc_`, from the paired hub only.
public struct LocateRequest: Hashable, Sendable {
    public static let prefix = "loc_"
    public var id: String

    public init(id: String) { self.id = id }

    public init?(userInfo: [AnyHashable: Any], pairedRelayHub: String?) {
        let found: String?
        if let relayed = RelayedPush(userInfo: userInfo) {
            guard relayed.relayHub == pairedRelayHub else { return nil }
            found = relayed.ref
        } else {
            found = (userInfo["hub"] as? [String: Any])?["locate"] as? String
        }
        guard let found, found.hasPrefix(Self.prefix), found.count <= 64 else { return nil }
        self.init(id: found)
    }
}

extension SilentRefresh {
    /// A silent push: this app's own server names what changed; a relayed one from the paired
    /// hub carries nothing, so every list is fetched again; one from another hub is ignored.
    public init?(userInfo: [AnyHashable: Any], pairedRelayHub: String?) {
        if let relayed = RelayedPush(userInfo: userInfo) {
            guard relayed.relayHub == pairedRelayHub else { return nil }
            self.init(changed: RefreshedList.allCases.map(\.rawValue))
        } else {
            self.init(userInfo: userInfo)
        }
    }
}
