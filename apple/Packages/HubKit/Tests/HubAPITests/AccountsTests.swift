import Foundation
import HubCore
import HubFixtures
import Testing
@testable import HubAPI

@Suite("Accounts (§28)")
struct AccountsTests {
    // MARK: PKCE and Google's page

    @Test("PKCE: RFC 7636's own example, and a fresh verifier of 43 unreserved characters")
    func pkce() {
        // RFC 7636, appendix B.
        let rfc = PKCE(verifier: "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
        #expect(rfc.challenge == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")

        let fresh = PKCE.make()
        #expect(fresh.verifier.count == 43)
        let unreserved = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
        #expect(fresh.verifier.unicodeScalars.allSatisfy(unreserved.contains))
        #expect(fresh.challenge == PKCE.challenge(for: fresh.verifier))
        #expect(!fresh.challenge.contains("=") && !fresh.challenge.contains("+") && !fresh.challenge.contains("/"))
        #expect(PKCE.make().verifier != fresh.verifier)
    }

    @Test("Google's page asks for the scopes of the services ticked, offline, with the S256 challenge")
    func googleAuthorizeURL() throws {
        let page = try HubJSON.decode(AccountsPage.self, from: Fixtures.data("accounts"))
        let google = try #require(page.providers.first { $0.id == .google })
        let app = try #require(google.oauth?.app)
        #expect(google.signsInWithGoogle && !google.signsInWithCode && google.takesPassword)
        #expect(app.callbackScheme == "com.googleusercontent.apps.000000000000-demo")

        let pkce = PKCE(verifier: "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
        let choices = AccountChoices(mail: .init(on: true, access: .write), calendar: .init(on: true, access: .read))
        let url = try #require(GoogleSignIn.authorizeURL(app, choices: choices, pkce: pkce, state: "s1"))
        let items = Dictionary(
            uniqueKeysWithValues: (URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []).map { ($0.name, $0.value ?? "") })
        #expect(url.host == "accounts.google.com")
        #expect(items["client_id"] == app.clientID && items["redirect_uri"] == app.redirectURI)
        #expect(items["response_type"] == "code" && items["code_challenge_method"] == "S256")
        #expect(items["code_challenge"] == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")
        #expect(items["access_type"] == "offline" && items["prompt"] == "consent" && items["include_granted_scopes"] == "true")
        // The hub lists no mail scope: Gmail stays on an app password, even with mail ticked.
        #expect(items["scope"] == "openid email https://www.googleapis.com/auth/calendar.readonly")
        #expect(google.servicesWithSignIn == [.calendar] && google.servicesWithPassword == [.mail])
        #expect(items["state"] == "s1" && items["code_verifier"] == nil)

        let write = GoogleSignIn.scopes(app, for: AccountChoices(calendar: .init(on: true, access: .write)))
        #expect(write.contains("calendar.events") && !write.contains("mail.google.com"))
    }

    @Test("Google's answer: the code with the right state, a refusal, someone else's sign-in")
    func googleCallback() throws {
        let back = try #require(URL(string: "com.googleusercontent.apps.x:/oauth2redirect?state=s1&code=4/0Ab"))
        #expect(try GoogleSignIn.code(from: back, state: "s1") == "4/0Ab")
        #expect(throws: GoogleSignIn.CallbackError.wrongState) { try GoogleSignIn.code(from: back, state: "s2") }
        let refused = try #require(URL(string: "com.googleusercontent.apps.x:/oauth2redirect?error=access_denied&state=s1"))
        #expect(throws: GoogleSignIn.CallbackError.refused("access_denied")) { try GoogleSignIn.code(from: refused, state: "s1") }
    }

    // MARK: Reading what the hub sends

    @Test("A value or a field from a later hub never costs the page")
    func lenient() throws {
        let json = """
            {"providers": [{"id": "proton", "name": "Proton", "auth": ["password", "passkey"], "services": ["mail", "notes"]}, 3],
             "accounts": [{"id": "acc_1", "provider": "proton", "label": null, "address": "jo@example.com", "status": "frozen",
                           "services": {"mail": {"on": true, "access": "admin", "new_thing": 1},
                                        "calendar": {"on": true, "calendars": [{"id": "a"}, {"name": "no id"}]},
                                        "notes": {"on": true}}},
                          {"provider": "icloud"}],
             "later": true}
            """
        let page = try HubJSON.decode(AccountsPage.self, from: Data(json.utf8))
        #expect(page.providers.count == 1)
        #expect(page.providers[0].id == .unknown && page.providers[0].rawID == "proton")
        #expect(page.providers[0].auth == [.password] && page.providers[0].services == [.mail])
        #expect(page.accounts.count == 1)
        let account = page.accounts[0]
        #expect(account.label == "jo@example.com" && account.status == .unknown && account.provider == .unknown)
        #expect(account.services.mail?.access == .read)
        #expect(account.services.calendar?.calendars.map(\.id) == ["a"])
        #expect(account.offered == [.mail, .calendar] && account.runs(.mail) && !account.runs(.contacts))
    }

    @Test("A password never comes back: the account answered holds none")
    func secretsGoOneWay() async throws {
        let mock = fixedMock()
        let form = PasswordAccountForm(
            provider: "fastmail", address: "sam@fastmail.example.com", password: "app-password-1234",
            services: AccountChoices(mail: .init(on: true, access: .read)))
        let made = try await mock.send(Routes.Accounts.add(form)).account
        let encoded = String(decoding: try HubJSON.encode(made), as: UTF8.self)
        #expect(!encoded.contains("app-password-1234"))
        let listed = await mock.recordedRequests().last { $0.method == "GET" }
        #expect(listed == nil || !(String(decoding: listed?.body ?? Data(), as: UTF8.self).contains("app-password")))
        let sent = await mock.recordedRequests().last { $0.path == "/accounts" && $0.method == "POST" }
        #expect(sent?.headers["Idempotency-Key"] != nil)
    }

    // MARK: The mock hub

    @Test("Accounts: list, add with a password, refused, already there, pause, calendars, remove")
    func passwordAccounts() async throws {
        let mock = fixedMock()
        let page = try await mock.send(Routes.Accounts.list())
        #expect(page.providers.map(\.id) == [.icloud, .google, .microsoft, .fastmail, .hostinger, .ovh, .other])
        #expect(page.accounts.map(\.provider) == [.icloud, .google, .fastmail])
        #expect(page.accounts[0].source == .server && page.accounts[2].status == .paused)

        let choices = AccountChoices(mail: .init(on: true, access: .write), calendar: .init(on: true, access: .write), contacts: .init(on: true))
        var form = PasswordAccountForm(provider: "icloud", address: "jo@icloud.example.com", password: "wrong", services: choices)
        await #expect(throws: APIError.server(status: 422, code: "sign_in_failed", detail: "The server refused the login.")) {
            try await mock.send(Routes.Accounts.add(form))
        }
        form.password = "abcd-efgh-ijkl-mnop"
        let made = try await mock.send(Routes.Accounts.add(form)).account
        #expect(made.provider == .icloud && made.runs(.mail) && made.runs(.calendar) && made.runs(.contacts))
        #expect(made.services.mail?.access == .write && made.services.calendar?.calendars.first?.write == true)
        await #expect(throws: APIError.server(status: 409, code: "exists", detail: "This account is already listed.")) {
            try await mock.send(Routes.Accounts.add(form))
        }
        let microsoft = PasswordAccountForm(provider: "microsoft", address: "sam@outlook.example.com", password: "x", services: choices)
        await #expect(throws: APIError.server(status: 409, code: "not_available", detail: "Outlook, Microsoft 365 signs in on its own page here.")) {
            try await mock.send(Routes.Accounts.add(microsoft))
        }

        let paused = try await mock.send(Routes.Accounts.update(made.id, AccountChanges(paused: true))).account
        #expect(paused.paused && paused.status == .paused && !paused.runs(.mail))
        let mailPaused = try await mock.send(
            Routes.Accounts.update(made.id, AccountChanges(paused: false, services: AccountServiceChanges(mail: AccountMailChange(paused: true))))
        ).account
        #expect(!mailPaused.runs(.mail) && mailPaused.runs(.calendar))
        // This hub sends: each mailbox has its switch, refused where the mailbox can't send.
        let sending = try await mock.send(Routes.Accounts.update(made.id, AccountChanges(services: AccountServiceChanges(mail: AccountMailChange(send: true))))).account
        #expect(sending.services.mail?.send == true && sending.services.mail?.sendAvailable == true)
        let readOnly = page.accounts[2]
        #expect(readOnly.services.mail?.sendWhy != nil)
        await #expect(throws: APIError.server(status: 409, code: "cannot_send", detail: readOnly.services.mail?.sendWhy)) {
            try await mock.send(Routes.Accounts.update(readOnly.id, AccountChanges(services: AccountServiceChanges(mail: AccountMailChange(send: true)))))
        }

        // The default for new events: one among every account's calendars.
        let homeDefault = try await mock.send(Routes.Accounts.list()).accounts[0].services.calendar?.calendars.first?.isDefault
        #expect(homeDefault == true)
        let picked = try await mock.send(
            Routes.Accounts.update(
                made.id,
                AccountChanges(services: AccountServiceChanges(calendar: AccountCalendarChange(calendars: [AccountCalendarPick(id: "personal", isDefault: true)]))))
        ).account
        #expect(picked.services.calendar?.calendars.first?.isDefault == true)
        let after = try await mock.send(Routes.Accounts.list())
        #expect(after.accounts.flatMap { $0.services.calendar?.calendars ?? [] }.filter(\.isDefault).count == 1)

        _ = try await mock.send(Routes.Accounts.remove(made.id))
        _ = try await mock.send(Routes.Accounts.remove(made.id))
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Accounts.update(made.id, AccountChanges(paused: true))) }
    }

    @Test("Google from the app: the code goes to the hub; a calendar write asks for a new sign-in on a read-only one")
    func google() async throws {
        let mock = fixedMock()
        await #expect(throws: APIError.server(status: 409, code: "not_available", detail: "Mail from this provider takes an app password here.")) {
            try await mock.send(
                Routes.Accounts.addGoogle(
                    GoogleAppSignIn(code: "4/0Ab", codeVerifier: "v", redirectURI: "x:/y", services: AccountChoices(mail: .init(on: true, access: .read)))))
        }
        let choices = AccountChoices(calendar: .init(on: true, access: .write))
        await #expect(throws: APIError.server(status: 422, code: "sign_in_failed", detail: "Google refused the code.")) {
            try await mock.send(Routes.Accounts.addGoogle(GoogleAppSignIn(code: "denied", codeVerifier: "v", redirectURI: "x:/y", services: choices)))
        }
        let made = try await mock.send(
            Routes.Accounts.addGoogle(GoogleAppSignIn(code: "4/0Ab", codeVerifier: "v", redirectURI: "x:/y", services: choices))
        ).account
        #expect(made.auth == .oauth && made.services.calendar?.calendars.count == 2 && made.services.mail == nil && made.services.contacts == nil)

        // The Gmail of the fixtures was signed in read-only.
        await #expect(throws: APIError.server(status: 409, code: "reauthorize", detail: "Sign in again and allow new events.")) {
            try await mock.send(
                Routes.Accounts.update(
                    "acc_7c1e04d9",
                    AccountChanges(services: AccountServiceChanges(calendar: AccountCalendarChange(calendars: [AccountCalendarPick(id: "primary", write: true)])))))
        }
        let hidden = try await mock.send(
            Routes.Accounts.update(
                "acc_7c1e04d9",
                AccountChanges(services: AccountServiceChanges(calendar: AccountCalendarChange(calendars: [AccountCalendarPick(id: "primary", show: false)]))))
        ).account
        #expect(hidden.services.calendar?.calendars.first?.show == false)
    }

    @Test("Microsoft's device code: waiting, then done with the account; given up")
    func microsoft() async throws {
        let mock = fixedMock()
        let choices = AccountChoices(mail: .init(on: true, access: .read), calendar: .init(on: true, access: .read))
        let flow = try await mock.send(Routes.Accounts.startMicrosoft(choices)).flow
        #expect(flow.status == .waiting && flow.userCode == "B7KQ-9XWM" && flow.verificationURI?.host == "microsoft.com" && flow.interval == 5)
        #expect(try await mock.send(Routes.Accounts.flow(flow.id)).flow.status == .waiting)
        let done = try await mock.send(Routes.Accounts.flow(flow.id)).flow
        #expect(done.status == .done && done.status.isOver && done.account?.provider == .microsoft)
        #expect(try await mock.send(Routes.Accounts.list()).accounts.contains { $0.id == done.account?.id })

        let other = try await mock.send(Routes.Accounts.startMicrosoft(choices)).flow
        _ = try await mock.send(Routes.Accounts.cancelFlow(other.id))
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.Accounts.flow(other.id)) }

        let web = try await mock.send(Routes.Accounts.startGoogleWeb(choices)).flow
        #expect(web.provider == .google && web.authorizeURL?.host == "accounts.google.com" && web.userCode == nil)
    }

    @Test("A hub without accounts answers 404: the feature hides")
    func feature() {
        #expect(HubFeature(rootPath: "/accounts") == .accounts)
        #expect(HubFeature.accounts.rawValue == "accounts")
    }
}
