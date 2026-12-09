import Foundation
import HubCore
import HubFixtures

extension MockServer {
    /// `POST /features/connectors/sign-in`, `…/complete`, `DELETE …/{name}` (hub-api.md §2.9):
    /// the demo's service takes any code and signs in as alex@example.com; nothing is opened.
    func connectorSignInRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        // parts: ["features", "connectors", "sign-in", …]
        switch (request.method, parts.count) {
        case ("POST", 3):
            let start = try request.decode(ConnectorSignInStart.self)
            guard ConnectorSignIn.isValidName(start.name) else {
                throw .invalid(field: "name", detail: Self.connectorWords["name"]?[HubLanguage.code] ?? "")
            }
            guard start.url.hasPrefix("https://"), URLComponents(string: start.url)?.host?.isEmpty == false else {
                throw .invalid(field: "url", detail: Self.mockWords["url"]?[HubLanguage.code] ?? "")
            }
            let state = "demo-state-\(db.connectorSignIns.count + 1)-\(start.name)"
            db.connectorSignIns[state] = start
            var address = URLComponents(string: "https://auth.example.com/authorize")!
            address.queryItems = [
                URLQueryItem(name: "response_type", value: "code"),
                URLQueryItem(name: "client_id", value: "demo-client"),
                URLQueryItem(name: "redirect_uri", value: start.redirectURI),
                URLQueryItem(name: "code_challenge", value: "demo-challenge"),
                URLQueryItem(name: "code_challenge_method", value: "S256"),
                URLQueryItem(name: "state", value: state),
            ]
            let started = ConnectorSignInStarted.Started(
                id: "si_demo\(db.connectorSignIns.count)", authorizeURL: address.url!.absoluteString, redirectURI: start.redirectURI)
            return .json(ConnectorSignInStarted(signIn: started), status: 201)

        case ("POST", 4) where parts[3] == "complete":
            let completion = try request.decode(ConnectorSignInCompletion.self)
            guard let start = db.connectorSignIns.removeValue(forKey: completion.state) else {
                throw .server(status: 404, code: "no_sign_in", detail: Self.connectorWords["over"]?[HubLanguage.code])
            }
            if completion.error != nil || completion.code == nil {
                let (feature, sheet) = try connectorsState()
                return .json(ConnectorSignInCompleted(
                    signIn: .init(status: .declined, name: start.name), feature: feature, settings: sheet))
            }
            let account = "alex@example.com"
            let item: JSONValue = .object([
                "name": .string(start.name),
                "label": .string(start.label ?? start.name),
                "url": .string(start.url),
                "token": .object(["set": .bool(false)]),
                "writes": .string(start.writes),
                ConnectorSignedIn.key: .object([
                    "account": .string(account), "at": .string(Instant.format(db.clock.now)), "revocable": .bool(true),
                ]),
            ])
            try updateConnectors { items in items.filter { Self.name(of: $0) != start.name } + [item] }
            let (feature, sheet) = try connectorsState()
            return .json(ConnectorSignInCompleted(
                signIn: .init(status: .connected, name: start.name, account: account), feature: feature, settings: sheet))

        case ("DELETE", 4):
            let name = parts[3]
            let (_, before) = try connectorsState()
            let items = before.fields.first?.value?.items ?? []
            guard let item = items.first(where: { Self.name(of: $0) == name }), ConnectorSignedIn(item: item) != nil else {
                throw .server(status: 404, code: "not_signed_in", detail: Self.connectorWords["not_signed_in"]?[HubLanguage.code])
            }
            try updateConnectors { items in items.filter { Self.name(of: $0) != name } }
            let (feature, sheet) = try connectorsState()
            return .json(ConnectorDisconnected(revoked: true, feature: feature, settings: sheet))

        default:
            throw .notFound
        }
    }

    private static func name(of item: JSONValue) -> String? {
        guard case .object(let object) = item, case .string(let name)? = object["name"] else { return nil }
        return name
    }

    private func connectorsState() throws(APIError) -> (FeatureState, FeatureSheet) {
        guard let sheet = db.featureSheets["connectors"],
            let feature = db.featureStates["connectors"] ?? Self.demoFeatures.first(where: { $0.name == "connectors" })
        else { throw .notFound }
        return (feature, sheet)
    }

    private func updateConnectors(_ change: ([JSONValue]) -> [JSONValue]) throws(APIError) {
        var (feature, sheet) = try connectorsState()
        guard let index = sheet.fields.firstIndex(where: { $0.kind == .objects }) else { throw .notFound }
        sheet.fields[index].value = .array(change(sheet.fields[index].value?.items ?? []))
        sheet.fields[index].from = "app"
        sheet.configured = !(sheet.fields[index].value?.items ?? []).isEmpty
        db.featureSheets["connectors"] = sheet
        feature.configure?.configured = sheet.configured
        feature.restartNeeded = true
        db.featureStates["connectors"] = feature
    }

    /// `GET /handoff-trust`, `POST /handoff-trust/requests`, `DELETE /handoff-trust/requests/{id}`
    /// (hub-api.md §6.2). Asking only ever makes a request wait: in the demo as on the hub, no
    /// call of the app approves.
    func handoffTrustRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, parts.count) {
        case ("GET", 1):
            return .json(db.handoffTrust)

        case ("POST", 2) where parts[1] == "requests":
            let computer = try request.decode(TrustAsk.self).computer.trimmingCharacters(in: .whitespaces).lowercased()
            guard computer.wholeMatch(of: /[a-z0-9][a-z0-9._-]{0,39}/) != nil, computer != "lineup" else {
                throw .invalid(field: "for", detail: "for is a computer's sync name, such as mac.")
            }
            var trust = db.handoffTrust
            let index = trust.computers.firstIndex { $0.computer == computer }
            if let index {
                switch trust.computers[index].status {
                case .approved: throw .server(status: 409, code: "approved", detail: "\(computer) already runs what the hub signs.")
                case .waiting: return .json(TrustAnswer(computer: trust.computers[index]))
                default: break
                }
            }
            let id = "\(db.clock.today)-\(computer)-allow-lineup-handoffs-to-self-run"
            let asked = TrustedComputer(
                computer: computer, status: .waiting, published: index.map { trust.computers[$0].published } ?? false,
                request: Self.trustRequest(id: id, at: db.clock.nowStamp, fingerprint: trust.fingerprint))
            if let index { trust.computers[index] = asked } else { trust.computers.append(asked) }
            db.handoffTrust = trust
            return .json(TrustAnswer(computer: asked), status: 201)

        case ("DELETE", 3) where parts[1] == "requests":
            var trust = db.handoffTrust
            guard let index = trust.computers.firstIndex(where: { $0.request?.id == parts[2] }) else { throw .notFound }
            guard trust.computers[index].status == .waiting else {
                throw .server(status: 409, code: "answered", detail: "The computer already answered this request.")
            }
            trust.computers[index].status = .withdrawn
            trust.computers[index].request?.closedAt = db.clock.nowStamp
            db.handoffTrust = trust
            return .json(TrustAnswer(computer: trust.computers[index]))

        default:
            throw .notFound
        }
    }

    static func trustRequest(id: String, at: String, fingerprint: String) -> TrustRequest {
        let runner = "bash ~/.claude/skills/handoff/handoff.sh"
        return TrustRequest(
            id: id, requestedAt: at, requestedBy: "iphone",
            approve: "\(runner) trust lineup \(fingerprint) && \(runner) sign \(id) && \(runner) done \(id)",
            refuse: "\(runner) cancel \(id)")
    }

    /// The demo's computers: the Mac waits, the PC said yes (Fixtures "handoff-trust").
    static let demoTrust: HandoffTrust =
        (try? Fixtures.decode(HandoffTrust.self, from: "handoff-trust")) ?? HandoffTrust(fingerprint: "", computers: [])

    static let connectorWords: [String: [String: String]] = [
        "name": [
            "en": "A short name in lowercase letters, digits and _, starting with a letter.",
            "fr": "Un nom court en minuscules, chiffres et _, qui commence par une lettre.",
            "es": "Un nombre corto en minúsculas, cifras y _, que empiece por una letra.",
            "zh": "简称只能使用小写字母、数字和 _，并以字母开头。",
        ],
        "over": [
            "en": "This sign-in is over: start it again.",
            "fr": "Cette connexion est terminée : recommence.",
            "es": "Este inicio de sesión ha terminado: vuelve a empezar.",
            "zh": "此次登录已结束：请重新开始。",
        ],
        "not_signed_in": [
            "en": "This connector has no sign-in.",
            "fr": "Ce connecteur n'a pas de connexion.",
            "es": "Este conector no tiene inicio de sesión.",
            "zh": "此连接器没有登录。",
        ],
    ]
}
