import Foundation
import HubAPI
import HubCore
import HubFixtures
import HubStore
import Testing

@testable import HubIntents

/// Pushes a hub sends through the relay (hub-api.md §11.4): shown only from the paired
/// hub, their `ref` expanded from that hub, the generic text kept when it cannot be.
struct PushSourceTests {
    static let known = "n_255f3a9d4c26a78096a8ce5b"

    func relayed(_ relayHub: String, ref: String? = known, category: String = "pr.attention") -> [AnyHashable: Any] {
        var userInfo: [AnyHashable: Any] = [
            "aps": ["alert": ["title": "Lineup", "body": "Something new for you"], "category": category, "mutable-content": 1],
            "relay_hub": relayHub,
        ]
        if let ref { userInfo["ref"] = ref }
        return userInfo
    }

    var client: MockHubClient { MockHubClient(options: MockOptions(clock: .fixed(Fixtures.now))) }

    @Test func thisServersOwnPushNeedsNoRelayID() {
        let userInfo: [AnyHashable: Any] = ["hub": ["n": "n_1", "kind": "pr.attention", "id": "widgets-412", "space": "pro"]]
        let expected = PushPayload(notificationID: "n_1", kind: .prAttention, id: "widgets-412", space: .pro)
        #expect(PushSource(userInfo: userInfo, pairedRelayHub: nil) == .direct(expected))
        #expect(PushSource(userInfo: userInfo, pairedRelayHub: "h_mine") == .direct(expected))
        #expect(PushSource(userInfo: ["aps": ["alert": "x"]], pairedRelayHub: "h_mine") == .other)
    }

    @Test func aRelayedPushFromThePairedHubBecomesItsPayload() {
        let source = PushSource(userInfo: relayed("h_mine"), pairedRelayHub: "h_mine")
        guard case .relayed(let push) = source else {
            Issue.record("the paired hub's push is accepted")
            return
        }
        #expect(push.ref == Self.known && push.kind == .prAttention)
        #expect(source.payload == PushPayload(notificationID: Self.known, kind: .prAttention, space: .pro))
    }

    @Test func anotherHubsPushIsDropped() async {
        let source = PushSource(userInfo: relayed("h_other"), pairedRelayHub: "h_mine")
        #expect(source.isForeign && source.payload == nil)
        #expect(PushSource(userInfo: relayed("h_other"), pairedRelayHub: nil).isForeign)
        // The `hub` object a hub might try to slip in is never read from a relayed push.
        var forged = relayed("h_other")
        forged["hub"] = ["n": "n_1", "kind": "pr.attention", "id": "widgets-412", "space": "pro"]
        #expect(PushSource(userInfo: forged, pairedRelayHub: "h_mine").isForeign)

        #expect(await source.confirmed { "h_mine" }.isForeign)
        #expect(await source.confirmed { nil }.isForeign)
        let rewrite = await PushRewrite.make(for: source, client: client) { false }
        #expect(rewrite.text == nil && rewrite.payload == nil)
    }

    @Test func aHubRegisteredAgainIsRecognisedFromItsAbout() async {
        let source = PushSource(userInfo: relayed("h_new"), pairedRelayHub: "h_old")
        var asked = 0
        let confirmed = await source.confirmed {
            asked += 1
            return "h_new"
        }
        #expect(asked == 1)
        guard case .relayed = confirmed else {
            Issue.record("the hub's current relay id is accepted")
            return
        }
    }

    @Test func aRefIsExpandedFromThePairedHub() async {
        let source = PushSource(userInfo: relayed("h_mine"), pairedRelayHub: "h_mine")
        let rewrite = await PushRewrite.make(for: source, client: client) { true }
        #expect(rewrite.text?.id == "shop-api-77-4dfef293")
        // Work titles are this server's choice for its own pushes; a relayed hub decides itself.
        #expect(rewrite.showsText)
        #expect(rewrite.payload?.id == "shop-api-77-4dfef293")
        #expect(rewrite.payload?.notificationID == Self.known)
        #expect(rewrite.payload?.userInfoObject["url"] == "hub://pr/shop-api-77-4dfef293")
    }

    @Test func aFailedFetchKeepsTheGenericTextAndTheRefForATap() async {
        let source = PushSource(userInfo: relayed("h_mine", ref: "n_000000000000000000000000"), pairedRelayHub: "h_mine")
        let rewrite = await PushRewrite.make(for: source, client: client) { false }
        #expect(rewrite.text == nil)
        #expect(rewrite.payload == PushPayload(notificationID: "n_000000000000000000000000", kind: .prAttention, space: .pro))
        #expect(rewrite.payload?.userInfoObject == ["n": "n_000000000000000000000000", "kind": "pr.attention", "space": "pro"])

        let bare = PushSource(userInfo: relayed("h_mine", ref: nil, category: "reminder.due"), pairedRelayHub: "h_mine")
        let unchanged = await PushRewrite.make(for: bare, client: client) { false }
        #expect(unchanged.text == nil && unchanged.payload == nil)
    }

    @Test func aWorkPushStillFollowsTheTitlesChoice() async {
        let source = PushSource(
            userInfo: ["hub": ["n": Self.known, "kind": "pr.attention", "space": "pro"]], pairedRelayHub: nil)
        let hidden = await PushRewrite.make(for: source, client: client) { true }
        #expect(hidden.text?.id == "shop-api-77-4dfef293" && !hidden.showsText)
    }

    /// A Pro push as the hub sends it now (`push-alert-work`): only the notification's id.
    @Test func aWithheldPushIsOursAndItsTextIsFetched() async throws {
        let object = try JSONSerialization.jsonObject(with: Fixtures.data("push-alert-work"))
        let userInfo = try #require(object as? [String: Any]) as [AnyHashable: Any]
        let source = PushSource(userInfo: userInfo, pairedRelayHub: "h_mine")
        guard case .direct(let payload) = source else {
            Issue.record("a withheld push from this server is its own")
            return
        }
        #expect(payload.withheld && payload.notificationID == Self.known && payload.isWork)
        let rewrite = await PushRewrite.make(for: source, client: client) { false }
        #expect(rewrite.text?.id == "shop-api-77-4dfef293" && rewrite.showsText)
        #expect(rewrite.payload?.kind == .prAttention && rewrite.payload?.id == "shop-api-77-4dfef293")
        #expect(rewrite.payload?.withheld == false)

        let unknown = PushSource(userInfo: ["hub": ["n": "n_000000000000000000000000"]], pairedRelayHub: nil)
        let failed = await PushRewrite.make(for: unknown, client: client) { false }
        #expect(failed.text == nil)
        #expect(failed.payload?.userInfoObject == ["n": "n_000000000000000000000000"])
    }

    @Test func aRelayedSilentPushRefreshesEverythingOnlyFromThePairedHub() {
        let silent: [AnyHashable: Any] = ["aps": ["content-available": 1], "relay_hub": "h_mine"]
        #expect(SilentRefresh(userInfo: silent, pairedRelayHub: "h_mine")?.lists == RefreshedList.allCases)
        #expect(SilentRefresh(userInfo: silent, pairedRelayHub: "h_other") == nil)
        let own: [AnyHashable: Any] = ["aps": ["content-available": 1], "hub": ["changed": ["dev"], "cleared": []]]
        #expect(SilentRefresh(userInfo: own, pairedRelayHub: nil)?.lists == [.dev])
    }

    @Test func theHubsRequestForAPositionIsReadBothWaysFromThePairedHubOnly() {
        let direct: [AnyHashable: Any] = [
            "aps": ["content-available": 1],
            "hub": ["changed": ["location"], "cleared": [], "locate": "loc_3f9a1c2b"],
        ]
        #expect(LocateRequest(userInfo: direct, pairedRelayHub: nil)?.id == "loc_3f9a1c2b")
        let relayed: [AnyHashable: Any] = ["aps": ["content-available": 1], "ref": "loc_3f9a1c2b", "relay_hub": "h_mine"]
        #expect(LocateRequest(userInfo: relayed, pairedRelayHub: "h_mine")?.id == "loc_3f9a1c2b")
        #expect(LocateRequest(userInfo: relayed, pairedRelayHub: "h_other") == nil)
        // A notification's ref, a silent refresh: no request.
        #expect(LocateRequest(userInfo: self.relayed("h_mine"), pairedRelayHub: "h_mine") == nil)
        let refresh: [AnyHashable: Any] = ["aps": ["content-available": 1], "hub": ["changed": ["dev"], "cleared": []]]
        #expect(LocateRequest(userInfo: refresh, pairedRelayHub: nil) == nil)
        // An app that knows no request still answers the direct one as the lost-phone ping.
        #expect(SilentRefresh(userInfo: direct, pairedRelayHub: nil)?.changed == ["location"])
    }

    @Test func theRelayIDIsKeptWithThePairing() throws {
        let keychain = KeychainStore(storage: MemorySecretStorage())
        try keychain.saveRelayHub("h_1")
        #expect(try keychain.pairing() == nil)
        try keychain.save(KeychainStore.Pairing(host: "hub.example.com", token: "t"))
        try keychain.saveRelayHub("h_1")
        #expect(try keychain.pairing()?.relayHub == "h_1")
        #expect(try keychain.pairing()?.token == "t")
    }

    @Test func aRelayIDIsNeverTakenOverPlainHTTPOrWithoutTheDeviceToken() throws {
        let keychain = KeychainStore(storage: MemorySecretStorage())
        try keychain.save(KeychainStore.Pairing(host: "http://localhost:8000", token: "t", relayHub: "h_1"))
        try keychain.saveRelayHub("h_evil")
        #expect(try keychain.pairing()?.relayHub == "h_1")
        try keychain.save(KeychainStore.Pairing(host: "http://localhost:8000", token: "t"))
        try keychain.saveRelayHub("h_evil")
        #expect(try keychain.pairing()?.relayHub == nil)
        // The answer it is read from again is one the hub gives to this device's token only.
        #expect(Routes.Hub.aboutAsDevice().requiresAuth)
        #expect(Routes.Devices.registerPush(PushRegistration(apnsToken: "aa", environment: .sandbox)).requiresAuth)
    }

    @Test func thePushRegistrationAnswerCarriesTheRelayID() throws {
        #expect(try Fixtures.decode(DeviceResponse.self, from: "device-push").relayHub == nil)
        var answer = try #require(JSONSerialization.jsonObject(with: Fixtures.data("device-push")) as? [String: Any])
        answer["relay_hub"] = "h_1"
        let relayed = try HubJSON.decode(DeviceResponse.self, from: JSONSerialization.data(withJSONObject: answer))
        #expect(relayed.relayHub == "h_1" && relayed.device.id == "d_162d8f3f")
        let about = try HubJSON.decode(HubAbout.self, from: Data(#"{"assistant_name": "Nova", "relay_hub": "h_2"}"#.utf8))
        #expect(about.relayHub == "h_2")
        #expect(try HubJSON.decode(HubAbout.self, from: Data("{}".utf8)).relayHub == nil)
    }
}
