import Foundation
import HubCore
import HubFixtures

// The remote browser (hub-api.md §2.5, "Fill a login"): its door, the login field in focus, and
// a fill as the hub checks it. The demo never keeps a value it was sent.

extension MockServer {
    /// The page the demo's door opens: a public site, as no remote browser runs here.
    static let demoBrowserPage = "https://www.example.com/"

    func browserRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, parts.dropFirst().joined(separator: "/")) {
        case ("POST", "door"):
            return .json(BrowserDoorLink(link: Self.demoBrowserPage, expiresIn: 600))

        case ("GET", "exits"):
            return .json(db.browserExits)

        case ("PUT", "exits"):
            let update = try request.decode(BrowserExitsUpdate.self)
            try checkExits(update)
            var exits = update.exits
            if !exits.contains(where: { $0.kind == .direct }) { exits.insert(BrowserExit(kind: .direct), at: 0) }
            db.browserExits.exits = exits
            db.browserExits.rules = update.rules
            return .json(db.browserExits)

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

    /// The demo's exits and rules (Fixtures "browser-exits").
    static let demoBrowserExits: BrowserExits =
        (try? Fixtures.decode(BrowserExits.self, from: "browser-exits")) ?? BrowserExits(exits: [BrowserExit(kind: .direct)])

    /// The hub's checks on a save: one exit of each kind, a rule per site pointing at an exit of
    /// the list, a node of the tailnet.
    private func checkExits(_ update: BrowserExitsUpdate) throws(APIError) {
        let kinds = update.exits.map(\.kind)
        guard !kinds.contains(.unknown), Set(kinds).count == kinds.count else {
            throw .invalid(field: "exits", detail: "At most one exit of each kind.")
        }
        let ids = Set(update.exits.map(\.id)).union(["direct"])
        guard update.rules.allSatisfy({ ids.contains($0.exit) }), Set(update.rules.map(\.domain)).count == update.rules.count else {
            throw .invalid(field: "rules", detail: "A site has one rule, pointing at an exit of the list.")
        }
        if let node = update.exits.first(where: { $0.kind == .home })?.node, !node.isEmpty,
            !(db.browserExits.nodes ?? []).contains(where: { $0.id == node })
        {
            throw .invalid(field: "exits", detail: "That is not an exit node of your tailnet.")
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
