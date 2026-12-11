import Foundation
import HubCore

// The remote browser (hub-api.md §2.5, "Fill a login"): its door, the login field in focus, and
// a fill as the hub checks it. The demo never keeps a value it was sent.

extension MockServer {
    /// The page the demo's door opens: a public site, as no remote browser runs here.
    static let demoBrowserPage = "https://www.example.com/"

    func browserRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, parts.dropFirst().joined(separator: "/")) {
        case ("POST", "door"):
            return .json(BrowserDoorLink(link: Self.demoBrowserPage, expiresIn: 600))

        case ("GET", "login-field"):
            var field = db.loginField
            field.vaults = vaultsOn()
            field.code = db.loginCode
            return .json(field)

        case ("POST", "fill"):
            let fill = try request.decode(FillIn.self)
            if let code = fill.code {
                guard fill.username == nil, fill.password == nil, code.count <= PasswordFill.codeLimit, !code.contains(where: \.isNewline) else {
                    throw .invalid(field: "code", detail: "A code alone, one line of at most 32 characters.")
                }
                guard db.loginField.origin == fill.origin else {
                    throw .server(status: 409, code: FillRefusal.originChanged.rawValue, detail: "The page is on another site now: nothing was typed.")
                }
                guard db.loginCode else {
                    throw .server(status: 409, code: FillRefusal.noField.rawValue, detail: "No code field on the page.")
                }
                db.loginCode = false
                db.browserFills += 1
                return .json(FillAnswer(filled: ["code"], codeStep: true))
            }
            try checkFill(origin: fill.origin)
            let filled = [("username", fill.username), ("password", fill.password)].compactMap { name, value in
                value.map { _ in name }
            }
            let values = [fill.username, fill.password].compactMap { $0 }
            guard !values.isEmpty else { throw .invalid(field: "password", detail: "A login or a password is needed.") }
            guard values.allSatisfy({ $0.count <= PasswordFill.limit && !$0.contains(where: \.isNewline) }) else {
                throw .invalid(field: "password", detail: "One line of at most 1024 characters.")
            }
            db.browserFills += 1
            return .json(FillAnswer(filled: filled, codeStep: true))

        case ("POST", "vault-fill"):
            let vaults = vaultsOn()
            guard let vault = vaults.first else { throw .notFound }
            try checkFill(origin: try request.decode(VaultFill.self).origin)
            db.browserFills += 1
            return .json(FillAnswer(filled: ["username", "password"], vault: vault, codeStep: true))

        default:
            throw .notFound
        }
    }

    /// The hub's checks at fill time: the page still on the origin shown, the focus on a login
    /// field of the page itself.
    private func checkFill(origin: String) throws(APIError) {
        let field = db.loginField
        guard field.origin == origin else {
            throw .server(status: 409, code: FillRefusal.originChanged.rawValue, detail: "The page is on another site now: nothing was typed.")
        }
        if field.inFrame {
            throw .server(status: 409, code: FillRefusal.inFrame.rawValue, detail: "The field is inside a frame of the page.")
        }
        if field.field == nil {
            throw .server(status: 409, code: FillRefusal.noField.rawValue, detail: "No login field has the focus.")
        }
    }

    /// The vaults the demo has on: those switched on in this run.
    private func vaultsOn() -> [String] {
        PasswordVault.features.compactMap { name in
            guard db.featureStates[name]?.on == true else { return nil }
            return String(name.dropFirst("vault_".count))
        }
    }

    /// The body as the hub reads it; the demo never stores it.
    private struct FillIn: Decodable {
        var origin: String
        var username: String?
        var password: String?
        var code: String?
    }
}
