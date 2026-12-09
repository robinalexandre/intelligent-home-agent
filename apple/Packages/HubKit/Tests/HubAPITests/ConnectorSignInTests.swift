import Foundation
import HubCore
import HubFixtures
import Testing

@testable import HubAPI

@Suite("A connector signed in from the app, and the computers asked (hub-api.md §2.10, §6.2)")
struct ConnectorSignInTests {
    @Test("The connectors' sheet offers the sign-in and says who each one is signed in as")
    func sheet() throws {
        let sheet = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-connectors").settings
        let servers = try #require(sheet.fields.first)
        #expect(servers.offersSignIn)
        let item = try #require(servers.value?.items.first)
        #expect(ConnectorSignedIn(item: item) == ConnectorSignedIn(account: "alex@example.com", at: "2026-12-09T09:12:00Z", revocable: true))
        // A hub before level 7 says nothing: no sign-in offered, no item signed in.
        let telegram = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-telegram").settings
        #expect(telegram.fields.allSatisfy { !$0.offersSignIn })
        #expect(ConnectorSignedIn(item: .object(["name": .string("bank")])) == nil)
        #expect(ConnectorSignedIn(item: .object(["signed_in": .null])) == nil)
    }

    @Test("What the server says of a sign-in is never sent back with the list")
    func notSentBack() throws {
        let sheet = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-connectors").settings
        var draft = SheetDraft(sheet: sheet)
        let kept = try #require(sheet.fields.first?.value?.items.first)
        let added: JSONValue = .object(["name": .string("crm"), "url": .string("https://crm.example.com/mcp"), "token": .string("tk-1")])
        draft.set("MCP_SERVERS", .array([kept, added]))
        let sent = try #require(draft.change.values["MCP_SERVERS"]?.items)
        guard case .object(let first) = sent[0] else { Issue.record("not an object"); return }
        #expect(first["signed_in"] == nil && first["token"] == nil && first["name"] == .string("qonto"))
    }

    @Test("The callback is the shared link host's, for the paired hub; a hub's own host has none")
    func redirect() {
        #expect(
            ConnectorSignIn.redirectURI(linkHost: "lineup-agent.tech", pairedHost: "Hub.Example.com:8443")?.absoluteString
                == "https://lineup-agent.tech/h/hub.example.com/connectors/callback")
        #expect(ConnectorSignIn.redirectURI(linkHost: "hub.example.com", pairedHost: "https://hub.example.com") == nil)
        #expect(ConnectorSignIn.redirectURI(linkHost: nil, pairedHost: "hub.example.com") == nil)
    }

    @Test("Only this sign-in's state, at its own address, hands a code to the server")
    func callback() throws {
        let redirect = URL(string: "https://lineup-agent.tech/h/hub.example.com/connectors/callback")!
        let page = URL(string: "https://auth.example.com/authorize?client_id=c&state=s-123&code_challenge=x")!
        let state = try #require(ConnectorSignIn.state(of: page))
        #expect(state == "s-123")
        let good = URL(string: "https://lineup-agent.tech/h/hub.example.com/connectors/callback?code=abc&state=s-123")!
        #expect(try ConnectorSignIn.completion(from: good, redirectURI: redirect, state: state) == ConnectorSignInCompletion(state: "s-123", code: "abc"))
        let declined = URL(string: "https://lineup-agent.tech/h/hub.example.com/connectors/callback?error=access_denied&state=s-123")!
        #expect(try ConnectorSignIn.completion(from: declined, redirectURI: redirect, state: state).error == "access_denied")
        let replayed = URL(string: "https://lineup-agent.tech/h/hub.example.com/connectors/callback?code=abc&state=other")!
        #expect(throws: ConnectorSignIn.CallbackError.wrongState) {
            try ConnectorSignIn.completion(from: replayed, redirectURI: redirect, state: state)
        }
        // An error with another state is not this sign-in's either.
        let foreign = URL(string: "https://lineup-agent.tech/h/hub.example.com/connectors/callback?error=x&state=other")!
        #expect(throws: ConnectorSignIn.CallbackError.wrongState) {
            try ConnectorSignIn.completion(from: foreign, redirectURI: redirect, state: state)
        }
        let elsewhere = URL(string: "https://evil.example/h/hub.example.com/connectors/callback?code=abc&state=s-123")!
        #expect(throws: ConnectorSignIn.CallbackError.wrongAddress) {
            try ConnectorSignIn.completion(from: elsewhere, redirectURI: redirect, state: state)
        }
        let empty = URL(string: "https://lineup-agent.tech/h/hub.example.com/connectors/callback?state=s-123")!
        #expect(throws: ConnectorSignIn.CallbackError.noCode) {
            try ConnectorSignIn.completion(from: empty, redirectURI: redirect, state: state)
        }
    }

    @Test("A label suggests a short name the server takes")
    func names() {
        #expect(ConnectorSignIn.suggestedName(for: "Qonto") == "qonto")
        #expect(ConnectorSignIn.suggestedName(for: "Ma Banque Pro") == "ma_banque_pro")
        #expect(ConnectorSignIn.suggestedName(for: "2 Crédit") == "credit")
        #expect(ConnectorSignIn.isValidName("bank") && !ConnectorSignIn.isValidName("Bank") && !ConnectorSignIn.isValidName("1bank"))
    }

    @Test("Routes: start, complete with the code in the body, disconnect; ask, withdraw")
    func routes() throws {
        let start = Routes.Connectors.startSignIn(
            ConnectorSignInStart(name: "qonto", url: " https://mcp.qonto.com/mcp ", label: "Qonto", scope: "", redirectURI: "https://r"))
        #expect(start.routeDescription == "POST /features/connectors/sign-in")
        let body = bodyObject(start.body)
        #expect(body["url"] as? String == "https://mcp.qonto.com/mcp" && body["redirect_uri"] as? String == "https://r")
        #expect(body["scope"] == nil && body["client_id"] == nil && body["writes"] as? String == "off")
        let complete = Routes.Connectors.completeSignIn(ConnectorSignInCompletion(state: "s", code: "c"))
        #expect(complete.routeDescription == "POST /features/connectors/sign-in/complete")
        #expect(bodyObject(complete.body) as NSDictionary == ["state": "s", "code": "c"] as NSDictionary)
        #expect(!complete.path.contains("c=") && query(complete)["code"] == nil)
        #expect(Routes.Connectors.disconnect("qonto").routeDescription == "DELETE /features/connectors/sign-in/qonto")

        #expect(Routes.HandoffTrust.get().routeDescription == "GET /handoff-trust")
        let ask = Routes.HandoffTrust.ask("mac")
        #expect(ask.routeDescription == "POST /handoff-trust/requests" && ask.idempotencyKey != nil)
        #expect(bodyObject(ask.body) as NSDictionary == ["for": "mac"] as NSDictionary)
        #expect(Routes.HandoffTrust.withdraw("2026-12-09-x").routeDescription == "DELETE /handoff-trust/requests/2026-12-09-x")
    }

    @Test("The computers decode leniently; only a request not waiting nor approved may be made")
    func computers() throws {
        let trust = try Fixtures.decode(HandoffTrust.self, from: "handoff-trust")
        let byName = Dictionary(uniqueKeysWithValues: trust.computers.map { ($0.computer, $0) })
        #expect(byName["mac"]?.status == .waiting && byName["mac"]?.canAsk == false)
        #expect(byName["mac"]?.request?.id == "2026-12-09-mac-allow-lineup-handoffs-to-self-run")
        #expect(byName["windows"]?.status == .approved && byName["windows"]?.canAsk == false)
        #expect(byName["linux"]?.status == TrustedComputer.Status.none && byName["linux"]?.canAsk == true && byName["linux"]?.request == nil)
        let newer = #"{"fingerprint": "SHA256:x", "computers": [{"computer": "pc", "status": "paused"}, {"status": "waiting"}]}"#
        let read = try HubJSON.decode(HandoffTrust.self, from: Data(newer.utf8))
        #expect(read.computers.map(\.computer) == ["pc"] && read.computers[0].status == .unknown && read.computers[0].canAsk)
    }

    @Test("The line to copy comes from a fixed template, only from an id and a key that read as the hub writes them")
    func commands() throws {
        let fingerprint = "SHA256:Wb3cY3m1d6qQb0n6cFQe4d2l0pXo8sXJm3r1h0Yc5tA"
        let id = "2026-12-09-mac-allow-lineup-handoffs-to-self-run"
        let lines = try #require(TrustCommands(requestID: id, fingerprint: fingerprint))
        let runner = "bash ~/.claude/skills/handoff/handoff.sh"
        #expect(lines.approve == "\(runner) trust lineup '\(fingerprint)' && \(runner) sign '\(id)' && \(runner) done '\(id)'")
        #expect(lines.refuse == "\(runner) cancel '\(id)'")
        #expect(TrustCommands(requestID: id, fingerprint: fingerprint + "=") != nil)
        for bad in [
            "x; rm -rf ~", "2026-12-09-a$(id)", "2026-12-09-Mac", "2026-12-09-a b", "2026-12-09-a'b", "2026-12-09-",
            "26-12-09-mac", "2026-12-09-" + String(repeating: "a", count: 101), "2026-12-09-mac\n", "2026-12-09-mac && id",
        ] {
            #expect(TrustCommands(requestID: bad, fingerprint: fingerprint) == nil, "\(bad)")
        }
        for bad in [
            "", "SHA256:short", "sha256:Wb3cY3m1d6qQb0n6cFQe4d2l0pXo8sXJm3r1h0Yc5tA", "MD5:Wb3cY3m1d6qQb0n6cFQe4d2l0pXo8sXJm3r1h0Yc5tA",
            fingerprint + "'; id; '", fingerprint + "x", "SHA256:Wb3cY3m1d6qQb0n6cFQe4d2l0pXo8sXJm3r1h0Yc5t$",
        ] {
            #expect(TrustCommands(requestID: id, fingerprint: bad) == nil, "\(bad)")
        }
    }

    @Test("The demo signs in, disconnects, and asking a computer only ever makes it wait")
    func mock() async throws {
        let client = fixedMock()
        let started = try await client.send(Routes.Connectors.startSignIn(
            ConnectorSignInStart(name: "bank", url: "https://mcp.bank.example/mcp", label: "Bank", redirectURI: "https://lineup-agent.tech/h/hub.example.com/connectors/callback")))
        let state = try #require(URL(string: started.signIn.authorizeURL).flatMap(ConnectorSignIn.state(of:)))
        let done = try await client.send(Routes.Connectors.completeSignIn(ConnectorSignInCompletion(state: state, code: "demo")))
        #expect(done.signIn.status == .connected && done.signIn.account == "alex@example.com")
        let items = done.settings.fields.first?.value?.items ?? []
        #expect(items.contains { ConnectorSignedIn(item: $0) != nil && $0.objectString("name") == "bank" })
        do {
            _ = try await client.send(Routes.Connectors.completeSignIn(ConnectorSignInCompletion(state: state, code: "demo")))
            Issue.record("a state is spent once")
        } catch {
            #expect(error == .server(status: 404, code: "no_sign_in", detail: error.serverDetail))
        }
        let gone = try await client.send(Routes.Connectors.disconnect("bank"))
        #expect(gone.revoked && !(gone.settings.fields.first?.value?.items ?? []).contains { $0.objectString("name") == "bank" })

        let asked = try await client.send(Routes.HandoffTrust.ask("linux"))
        #expect(asked.computer.status == .waiting && asked.computer.request != nil)
        let again = try await client.send(Routes.HandoffTrust.ask("linux"))
        #expect(again.computer.status == .waiting)
        let withdrawn = try await client.send(Routes.HandoffTrust.withdraw(try #require(asked.computer.request?.id)))
        #expect(withdrawn.computer.status == .withdrawn)
        let trust = try await client.send(Routes.HandoffTrust.get())
        #expect(!trust.computers.contains { $0.computer == "linux" && $0.status == .approved })
    }
}

extension JSONValue {
    fileprivate func objectString(_ key: String) -> String? {
        guard case .object(let object) = self, case .string(let text)? = object[key] else { return nil }
        return text
    }
}

extension APIError {
    fileprivate var serverDetail: String? {
        if case .server(_, _, let detail) = self { return detail }
        return nil
    }
}
