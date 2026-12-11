import Foundation
import HubCore
import Testing

@testable import HubAPI

@Suite("Filling a login in the remote browser")
struct PasswordFillTests {
    @Test("The login field reads leniently: an unknown kind, a missing list or a wrong type never fail")
    func loginField() throws {
        let full = Data(#"{"field": "password", "origin": "https://www.example.com", "site": "example.com", "in_frame": false, "vaults": ["bitwarden"]}"#.utf8)
        let field = try HubJSON.decode(LoginField.self, from: full)
        #expect(field.field == .password && field.origin == "https://www.example.com" && field.site == "example.com")
        #expect(field.vaults == ["bitwarden"] && field.canFill && field.shownSite == "example.com")

        let none = try HubJSON.decode(LoginField.self, from: Data(#"{"field": null, "origin": null, "site": null, "in_frame": false}"#.utf8))
        #expect(none.field == nil && !none.canFill && none.vaults.isEmpty)

        let framed = try HubJSON.decode(LoginField.self, from: Data(#"{"field": "username", "origin": "https://a.example.org", "in_frame": true}"#.utf8))
        #expect(!framed.canFill && framed.shownSite == "a.example.org")

        let odd = try HubJSON.decode(LoginField.self, from: Data(#"{"field": "otp", "origin": "https://x.org", "in_frame": "no", "vaults": 3}"#.utf8))
        #expect(odd.field == .unknown && !odd.canFill && !odd.inFrame && odd.vaults.isEmpty)

        let notWeb = LoginField(field: .password, origin: "chrome://settings", site: nil)
        #expect(!notWeb.canFill)
    }

    @Test("The fill is sent once, with the origin shown and only the values given")
    func fillBody() async throws {
        let transport = StubTransport([.init(json: #"{"status": "filled", "filled": ["username", "password"]}"#)])
        let client = makeClient(transport)
        let fill = PasswordFill(origin: "https://www.example.com", username: "sam@example.com", password: "not-a-real-one")
        let answer = try await client.send(Routes.Browser.fill(fill))
        #expect(answer.filled == ["username", "password"])
        let requests = await transport.requests
        #expect(requests.count == 1)
        let request = try #require(requests.first)
        #expect(request.httpMethod == "POST" && request.url?.path == "/hub/v1/browser/fill")
        let body = bodyObject(request.httpBody)
        #expect(body["origin"] as? String == "https://www.example.com")
        #expect(body["username"] as? String == "sam@example.com" && body["password"] as? String == "not-a-real-one")
        #expect(request.value(forHTTPHeaderField: "Idempotency-Key") == nil)

        let passwordOnly = PasswordFill(origin: "https://www.example.com", username: "", password: "x")
        let encoded = bodyObject(try HubJSON.encoder().encode(passwordOnly))
        #expect(Set(encoded.keys) == ["origin", "password"])
    }

    @Test("A code goes alone, spaces taken out, and an older hub says no code and no code step")
    func code() throws {
        let fill = PasswordFill(origin: "https://a.org", username: nil, password: nil, fromChat: true, code: "482 915")
        #expect(fill.code == "482915" && fill.isSendable && fill.submit == true && fill.from == "chat")
        #expect(!PasswordFill(origin: "https://a.org", username: "sam", password: nil, code: "1").isSendable)
        #expect(!PasswordFill(origin: "https://a.org", username: nil, password: nil, code: String(repeating: "1", count: 33)).isSendable)
        #expect(Set(bodyObject(try HubJSON.encoder().encode(fill)).keys) == ["origin", "code", "from", "submit"])

        let older = try HubJSON.decode(LoginField.self, from: Data(#"{"field": null, "origin": "https://a.org"}"#.utf8))
        #expect(!older.code && !older.canEnterCode)
        let asks = try HubJSON.decode(LoginField.self, from: Data(#"{"field": null, "code": true, "origin": "https://a.org"}"#.utf8))
        #expect(asks.code && asks.canEnterCode && !asks.canFill)
        let answer = try HubJSON.decode(FillAnswer.self, from: Data(#"{"status": "filled", "filled": ["password"]}"#.utf8))
        #expect(!answer.codeStep)
        #expect(try HubJSON.decode(FillAnswer.self, from: Data(#"{"filled": ["password"], "code_step": true}"#.utf8)).codeStep)
    }

    @Test("A fill never shows its values in a description, a debug print or a mirror")
    func noValuesInDescriptions() {
        let fill = PasswordFill(origin: "https://www.example.com", username: "sam@example.com", password: "hunter2-fake")
        for text in [String(describing: fill), String(reflecting: fill), "\(fill)", Mirror(reflecting: fill).children.map { "\($0.value)" }.joined()] {
            #expect(!text.contains("hunter2-fake") && !text.contains("sam@example.com"))
        }
    }

    @Test("Only one line of at most 1024 characters, and at least one value, is sendable")
    func sendable() {
        #expect(PasswordFill(origin: "https://a.org", username: "sam", password: nil).isSendable)
        #expect(!PasswordFill(origin: "https://a.org", username: "", password: "").isSendable)
        #expect(!PasswordFill(origin: "https://a.org", username: nil, password: "a\nb").isSendable)
        #expect(!PasswordFill(origin: "https://a.org", username: String(repeating: "a", count: 1025), password: nil).isSendable)
    }

    @Test("The hub's refusals read as fill refusals, anything else does not")
    func refusals() async throws {
        for refusal in FillRefusal.allCases {
            let transport = StubTransport([.init(status: refusal.status, json: #"{"detail": "No.", "code": "\#(refusal.rawValue)"}"#)])
            do {
                _ = try await makeClient(transport).send(Routes.Browser.vaultFill(origin: "https://www.example.com"))
                Issue.record("expected a refusal")
            } catch {
                #expect(error.fillRefusal == refusal)
            }
        }
        #expect(APIError.notFound.fillRefusal == nil)
        #expect(APIError.server(status: 409, code: "something_else", detail: nil).fillRefusal == nil)
        #expect(APIError.server(status: 403, code: "untrusted_pairing", detail: nil).fillRefusal == .untrustedPairing)
        #expect(APIError.server(status: 409, code: "untrusted_pairing", detail: nil).fillRefusal == nil)
    }

    @Test("The demo hub checks the origin at fill time and never keeps the values")
    func mock() async throws {
        let client = fixedMock()
        let field = try await client.send(Routes.Browser.loginField())
        #expect(field.canFill && field.shownSite == "example.com" && field.vaults.isEmpty)
        let fill = PasswordFill(origin: try #require(field.origin), username: "sam@example.com", password: "fake-password")
        #expect(try await client.send(Routes.Browser.fill(fill)).filled == ["username", "password"])
        let recorded = await client.recordedRequests().filter { $0.path == "/browser/fill" }
        #expect(recorded.count == 1 && recorded[0].body == nil)

        do {
            _ = try await client.send(Routes.Browser.fill(PasswordFill(origin: "https://www.example.org", username: nil, password: "x")))
            Issue.record("expected origin_changed")
        } catch {
            #expect(error.fillRefusal == .originChanged)
        }
        // No vault on: the route is not there.
        do {
            _ = try await client.send(Routes.Browser.vaultFill(origin: "https://www.example.com"))
            Issue.record("expected not found")
        } catch {
            #expect(error == .notFound)
        }
        let door = try await client.send(Routes.Browser.door())
        #expect(door.url?.scheme == "https")
    }

    @Test("A vault turned on is offered and fills without any value on the phone")
    func mockVault() async throws {
        let client = fixedMock()
        await client.server.edit { db in
            db.featureStates["vault_bitwarden"] = FeatureState(name: "vault_bitwarden", label: "Bitwarden", on: true, served: true, switchable: true)
        }
        let field = try await client.send(Routes.Browser.loginField())
        #expect(field.vaults == ["bitwarden"])
        let answer = try await client.send(Routes.Browser.vaultFill(origin: "https://www.example.com"))
        #expect(answer.vault == "bitwarden" && PasswordVault.name(answer.vault ?? "") == "Bitwarden")
    }

    @Test("The demo lists the fill and both vaults in the web group, vaults off with a sheet")
    func features() async throws {
        let list = try await fixedMock().send(Routes.Features.list())
        let byName = Dictionary(uniqueKeysWithValues: list.features.map { ($0.name, $0) })
        #expect(byName["password_fill"]?.on == true && byName["password_fill"]?.group == "web_browser")
        for name in PasswordVault.features {
            let vault = try #require(byName[name])
            #expect(!vault.on && vault.hasConfigure && vault.group == "web_browser")
        }
        #expect(byName["browser"]?.served == true)
    }
}
