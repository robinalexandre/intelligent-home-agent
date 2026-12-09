import Foundation
import HubCore
import HubFixtures

// Devices and pairing (§2), settings, refresh and notification texts (§3, §4, §11), knowledge base (§14).

extension MockServer {
    /// The code `POST /pairing-codes` mints, and the one the previews pair with.
    static let mintedCode = "K7M4P9X2QF"
    /// Wrong codes before `POST /devices/pair` answers `429`.
    static let pairingAttempts = 5

    func devicesRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        let clock = db.clock
        let id = parts.count > 1 ? parts[1] : ""
        switch (request.method, Self.shape(parts, words: ["pairing-codes", "devices", "pair", "me", "push"])) {
        case ("POST", "pairing-codes"):
            let body = try request.decode(PairingCodeRequest.self)
            guard body.kind != .unknown else { throw .invalid(field: "kind", detail: "app or uploader") }
            let code = Self.mintedCode
            return .json(
                PairingCode(
                    code: code, expiresAt: clock.now.addingTimeInterval(600),
                    pairURL: "hub://pair?host=\(Self.host)&code=\(code)"), status: 201)

        case ("POST", "devices/pair"):
            let body = try request.decode(PairRequest.self)
            // As the hub: only a minted code pairs; wrong codes count toward its rate limit.
            if db.wrongPairings >= Self.pairingAttempts { throw .rateLimited(retryAfter: .seconds(60)) }
            guard body.code == Self.mintedCode else {
                db.wrongPairings += 1
                throw .notFound
            }
            guard (1...60).contains(body.name.count) else { throw .invalid(field: "name", detail: "1 to 60 characters") }
            for index in db.devices.indices { db.devices[index].isMe = false }
            let device = Device(
                id: "d_\(db.nextHex(8))", name: body.name, kind: .app, platform: body.platform, machine: body.machine,
                appVersion: body.appVersion, createdAt: clock.now, lastSeenAt: clock.now,
                pairedBy: "agent",
                push: Device.Push(registered: false, environment: nil), isMe: true)
            db.devices.append(device)
            unpaired = false
            return .json(PairResponse(device: device, token: Self.token), status: 201)

        case ("GET", "devices"):
            return .json(DevicesResponse(devices: db.devices.filter { $0.revokedAt == nil }))

        case ("GET", "devices/me"):
            return .json(DeviceResponse(device: try me()))

        case ("PATCH", "devices/me"):
            let update = try request.decode(DeviceUpdateIn.self)
            let index = try meIndex()
            if let name = update.name {
                guard (1...60).contains(name.count) else { throw .invalid(field: "name", detail: "1 to 60 characters") }
                db.devices[index].name = name
            }
            if let machine = update.machine { db.devices[index].machine = machine }
            if let version = update.appVersion { db.devices[index].appVersion = version }
            return .json(DeviceResponse(device: db.devices[index]))

        case ("PUT", "devices/me/push"):
            let registration = try request.decode(PushRegistrationIn.self)
            let index = try meIndex()
            db.devices[index].push = Device.Push(registered: true, environment: registration.environment)
            return .json(DeviceResponse(device: db.devices[index]))

        case ("DELETE", "devices/me/push"):
            let index = try meIndex()
            db.devices[index].push = Device.Push(registered: false, environment: nil)
            return .noContent

        case ("DELETE", "devices/*"):
            guard let index = db.devices.firstIndex(where: { $0.id == id && $0.revokedAt == nil }) else {
                throw .notFound
            }
            var revoking = [db.devices[index].id]
            while let current = revoking.popLast() {
                guard let at = db.devices.firstIndex(where: { $0.id == current && $0.revokedAt == nil }) else { continue }
                db.devices[at].revokedAt = clock.now
                if db.devices[at].isMe { unpaired = true }
                if request.value("cascade") == "true" {
                    revoking += db.devices.filter { $0.pairedBy == current && $0.revokedAt == nil }.map(\.id)
                }
            }
            return .noContent

        default:
            throw .notFound
        }
    }

    /// `GET /features`, `PUT /features/{name}` (hub-api.md §2.5). Demo mode shows everything:
    /// every feature is on, and a switch answers as the hub would without hiding anything.
    func featuresRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        let features = Self.demoFeatures.map { db.featureStates[$0.name] ?? $0 }
        switch (request.method, parts.count) {
        case ("GET", 1):
            let needed = features.contains { $0.restartNeeded }
            return spoken(.json(FeatureList(features: features, restart: FeatureRestart(available: true, needed: needed))))
        case ("PUT", 2):
            guard var feature = features.first(where: { $0.name == parts[1] }) else { throw .notFound }
            feature.on = try request.decode(FeatureSwitch.self).on
            feature.served = feature.on && !feature.restartNeeded
            db.featureStates[feature.name] = feature
            return spoken(.json(FeatureAnswer(feature: feature)))
        case (_, 3) where parts[2] == "settings" || parts[2] == "test":
            guard let sheet = db.featureSheets[parts[1]], let feature = features.first(where: { $0.name == parts[1] })
            else { throw .notFound }
            return try featureSheetRoute(request, feature: feature, sheet: sheet, test: parts[2] == "test")
        default:
            throw .notFound
        }
    }

    /// `GET`/`PUT /features/{name}/settings`, `POST /features/{name}/test` (hub-api.md §2.8): the
    /// hub's checks that a demo can show (a required field, an address the server never calls),
    /// a secret kept as "set" and never served again.
    private func featureSheetRoute(
        _ request: MockRequest, feature: FeatureState, sheet: FeatureSheet, test: Bool
    ) throws(APIError) -> MockResponse {
        switch (request.method, test) {
        case ("GET", false):
            return spoken(.json(FeatureSheetAnswer(settings: sheet)))
        case ("PUT", false):
            let change = try request.decode(FeatureSheetChange.self)
            try Self.check(change, sheet: sheet)
            var updated = sheet
            for index in updated.fields.indices {
                let key = updated.fields[index].key
                if change.remove.contains(key) {
                    updated.fields[index].set = updated.fields[index].kind == .secret ? false : nil
                    updated.fields[index].value = updated.fields[index].kind == .secret ? nil : .null
                    updated.fields[index].from = nil
                } else if let value = change.values[key] {
                    if updated.fields[index].kind == .secret {
                        updated.fields[index].set = true
                    } else {
                        updated.fields[index].value = value
                    }
                    updated.fields[index].from = "app"
                }
            }
            updated.configured = updated.fields.allSatisfy { field in
                guard field.required else { return true }
                return field.kind == .secret ? field.set == true : !SheetDraft.isBlank(field.value)
            }
            db.featureSheets[feature.name] = updated
            var state = feature
            state.configure?.configured = updated.configured
            if updated.configured {
                state.missing = nil
                state.switchable = true
                state.restartNeeded = updated.applies != .live
            }
            db.featureStates[feature.name] = state
            return spoken(.json(FeatureSheetSaved(feature: state, settings: updated)))
        case ("POST", true):
            let values = try request.decode(FeatureTestRequest.self).values
            try Self.check(FeatureSheetChange(values: values), sheet: sheet)
            return .json(FeatureTestResult(ok: true, message: Self.mockWords["ok"]?[HubLanguage.code] ?? "It works."))
        default:
            throw .notFound
        }
    }

    /// What the hub refuses that a demo can show: a required field blanked, an address on the
    /// server itself.
    static func check(_ change: FeatureSheetChange, sheet: FeatureSheet) throws(APIError) {
        for field in sheet.fields {
            if field.required, change.remove.contains(field.key) {
                throw .invalid(field: field.key, detail: mockWords["required"]?[HubLanguage.code] ?? "This is needed.")
            }
            guard let value = change.values[field.key] else { continue }
            if field.required, SheetDraft.isBlank(value) {
                throw .invalid(field: field.key, detail: mockWords["required"]?[HubLanguage.code] ?? "This is needed.")
            }
            if field.kind == .url, case .string(let text) = value {
                let host = URLComponents(string: text)?.host ?? ""
                guard text.hasPrefix("http://") || text.hasPrefix("https://"), !host.isEmpty else {
                    throw .invalid(field: field.key, detail: mockWords["url"]?[HubLanguage.code] ?? "")
                }
                if ["localhost", "127.0.0.1", "169.254.169.254"].contains(host) {
                    let words = mockWords["refused"]?[HubLanguage.code] ?? "{host}"
                    throw .invalid(field: field.key, detail: words.replacingOccurrences(of: "{host}", with: host))
                }
            }
        }
    }

    /// The hub's sentences the demo says, in its four languages (feature_settings.py).
    static let mockWords: [String: [String: String]] = [
        "ok": ["en": "It works.", "fr": "Ça marche.", "es": "Funciona.", "zh": "连接正常。"],
        "required": ["en": "This is needed.", "fr": "Ce champ est nécessaire.", "es": "Este campo es necesario.", "zh": "此项必填。"],
        "url": [
            "en": "An address starting with https:// (or http:// on your home network).",
            "fr": "Une adresse qui commence par https:// (ou http:// sur ton réseau local).",
            "es": "Una dirección que empiece por https:// (o http:// en tu red local).",
            "zh": "请输入以 https:// 开头的地址（家庭网络内可用 http://）。",
        ],
        "refused": [
            "en": "{host} is an address the server never calls (its own, or the cloud's).",
            "fr": "{host} est une adresse que le serveur n'appelle jamais (la sienne, ou celle du cloud).",
            "es": "{host} es una dirección a la que el servidor nunca llama (la suya o la de la nube).",
            "zh": "服务器从不调用 {host}（它自己的或云服务的地址）。",
        ],
    ]

    /// The sheets the demo has (Fixtures "feature-settings-*"); the other features show none.
    static let demoSheets: [String: FeatureSheet] = {
        var sheets: [String: FeatureSheet] = [:]
        for name in ["telegram", "home_assistant", "connectors", "vault_bitwarden", "vault_onepassword"] {
            let fixture = "feature-settings-" + name.replacingOccurrences(of: "_", with: "-")
            if let sheet = try? Fixtures.decode(FeatureSheetAnswer.self, from: fixture).settings { sheets[name] = sheet }
        }
        return sheets
    }()

    /// `GET /main-channels`, `PUT /main-channels`: the hub's checks, at least one main chat and
    /// only configured ones.
    func mainChannelsRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        guard parts.count == 1 else { throw .notFound }
        switch request.method {
        case "GET":
            return .json(db.mainChannels)
        case "PUT":
            let wanted = try request.decode(MainChannelsUpdate.self).main
            guard !wanted.isEmpty else { throw .invalid(field: "main", detail: "Keep at least one main channel.") }
            let configured = Set(db.mainChannels.configured.map(\.id))
            if let refused = wanted.first(where: { !configured.contains($0) }) {
                throw .invalid(field: "main", detail: "Not a configured channel: \(refused).")
            }
            var answer = db.mainChannels
            answer.channels = answer.channels.map { channel in
                var copy = channel
                copy.main = wanted.contains(channel.id)
                return copy
            }
            answer.main = answer.channels.filter(\.main).map(\.id)
            answer.chosenInApp = true
            answer.updatedAt = db.clock.now
            answer.updatedBy = "dev_demo"
            db.mainChannels = answer
            return .json(answer)
        default:
            throw .notFound
        }
    }

    /// `GET`/`POST /server/bricks` (hub-api.md §2.9): the demo's supervisor adds what a row
    /// offers, one step further at each read (preparing, downloading, starting, checking, done),
    /// then the row reads as set up.
    func serverPartsRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        guard parts.count == 2, parts[1] == "bricks" else { throw .notFound }
        let features = Self.demoFeatures.map { db.featureStates[$0.name] ?? $0 }
        switch request.method {
        case "GET":
            if var job = db.serverJob, !job.isFinal {
                let order: [ServerJob.State] = [.preparing, .pulling, .starting, .checking, .done]
                let next = order[min((order.firstIndex(of: job.state) ?? 0) + 1, order.count - 1)]
                job.state = next
                job.stateLabel = Self.serverWords(next)
                job.isFinal = next.isFinal
                job.steps.append(next.rawValue)
                db.serverJob = job
                if next == .done, var feature = features.first(where: { $0.serverAdd.map(job.isFor) == true }) {
                    feature.serverAdd = nil
                    feature.notInApp = nil
                    feature.configure?.available = true
                    db.featureStates[feature.name] = feature
                }
            }
            let items = features.compactMap { feature in
                feature.serverAdd.map { ServerParts.Item(part: $0, on: false, features: [feature.name]) }
            }
            return .json(ServerParts(mode: "supervisor", available: true, items: items, job: db.serverJob))
        case "POST":
            let asked = try request.decode(ServerPartRequest.self)
            guard asked.confirmed else {
                throw .invalid(field: "confirmed", detail: "Confirm first: the app shows what it adds and downloads.")
            }
            guard let part = features.compactMap(\.serverAdd).first(where: { $0.kind.rawValue == asked.kind && $0.name == asked.name })
            else { throw .invalid(field: "name", detail: "name is one of the parts GET /server/bricks lists.") }
            let job = ServerJob(
                id: "job-\(db.counter)", kind: part.kind.rawValue, name: part.name, label: part.label, state: .preparing,
                stateLabel: Self.serverWords(.preparing), steps: ["preparing"])
            db.serverJob = job
            return .json(ServerJobAnswer(job: job), status: 202)
        default:
            throw .notFound
        }
    }

    /// The supervisor's steps as the hub says them (server_bricks.py, STATE_WORDS).
    static func serverWords(_ state: ServerJob.State) -> String {
        let words: [ServerJob.State: [String: String]] = [
            .preparing: ["en": "Getting ready", "fr": "Préparation", "es": "Preparando", "zh": "准备中"],
            .pulling: ["en": "Downloading", "fr": "Téléchargement", "es": "Descargando", "zh": "下载中"],
            .starting: ["en": "Starting", "fr": "Démarrage", "es": "Iniciando", "zh": "启动中"],
            .checking: [
                "en": "Checking it answers", "fr": "Vérification qu'il répond", "es": "Comprobando que responde", "zh": "检查是否响应",
            ],
            .done: ["en": "Done", "fr": "Terminé", "es": "Hecho", "zh": "完成"],
        ]
        return words[state]?[HubLanguage.code] ?? words[state]?["en"] ?? state.rawValue
    }

    /// `GET /to-connect`: what the hub's fixture leaves to connect (mail, calendar, drives).
    func toConnectRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        guard request.method == "GET", parts.count == 1 else { throw .notFound }
        return spoken(.json(Self.demoToConnect))
    }

    /// A fixture the mock serves as it is, in the demo's language.
    func spoken(_ response: MockResponse) -> MockResponse {
        guard !db.words.isAsWritten else { return response }
        var copy = response
        copy.body = Data(db.words.json(String(decoding: response.body, as: UTF8.self)).utf8)
        return copy
    }

    /// The hub's own `GET /features` (Fixtures "features"), with every screen the demo shows on:
    /// a screen of the app is on and switchable, push is set on each device, the assistant's own
    /// features keep the fixture's state, so the list shows its four states.
    static let demoFeatures: [FeatureState] = {
        let list = (try? Fixtures.decode(FeatureList.self, from: "features"))?.features ?? []
        return list.map { feature in
            var copy = feature
            // A Configure action only where the demo has the sheet to open.
            if demoSheets[feature.name] == nil { copy.configure = nil }
            // The demo starts with nothing waiting for a restart: a saved sheet brings the banner.
            if copy.restartNeeded {
                copy.restartNeeded = false
                copy.served = copy.on
            }
            // Signing is on in the demo, so its computers can be asked (hub-api.md §6.2).
            if copy.name == "handoff_signing" {
                copy.on = true
                copy.served = true
            }
            // The remote browser runs in the demo, so its page and the fill sheet can be shown.
            if feature.name == "browser" {
                copy.on = true
                copy.served = true
                copy.missing = nil
                copy.notInApp = nil
            }
            guard feature.feature != nil else { return copy }
            copy.on = true
            copy.served = true
            copy.switchable = true
            copy.missing = nil
            copy.restartNeeded = false
            copy.serverAdd = nil
            return copy
        }
    }()

    static let demoToConnect: ToConnectList =
        (try? Fixtures.decode(ToConnectList.self, from: "to-connect")) ?? ToConnectList(items: [])

    func miscRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        let clock = db.clock
        let id = parts.count > 1 ? parts[1] : ""
        switch (request.method, Self.shape(parts, words: ["settings", "refresh", "notifications"])) {
        case ("GET", "settings"):
            return .json(db.settings)

        case ("PUT", "settings"):
            let update = try request.decode(SettingsUpdate.self)
            if update.proGroups.contains(where: { $0.trimmingCharacters(in: .whitespaces).isEmpty }) {
                throw .invalid(field: "pro_groups", detail: "A Pro group may not be blank.")
            }
            db.settings.proGroups = update.proGroups.map { $0.lowercased() }
            if let topics = update.kbProTopics { db.settings.kbProTopics = topics }
            if let topics = update.kbPersoTopics { db.settings.kbPersoTopics = topics }
            if let names = update.proHosts { db.settings.proHosts = names }
            if let names = update.proRepos { db.settings.proRepos = names }
            if let names = update.proMachines { db.settings.proMachines = names }
            return .json(db.settings)

        case ("POST", "refresh"):
            let body = try request.decode(RefreshRequest.self)
            var refreshing: [Source] = []
            var skipped: [String: RefreshSkip] = [:]
            for source in body.sources {
                switch source {
                case .ado:
                    skipped["ado"] = .pcOnly
                case .notes:
                    db.touchNotes(by: "manual")
                    refreshing.append(.notes)
                case .github:
                    db.dev.sources.github?.refreshedAt = clock.now
                    db.dev.sources.github?.refreshedBy = "assistant"
                    refreshing.append(.github)
                case .kb:
                    db.graph?.sources?.kb?.refreshedAt = clock.now
                    refreshing.append(.kb)
                case .unknown:
                    break
                }
            }
            // As the hub: `sources` holds what was refreshed, as it stands now.
            let sources = Sources(
                github: refreshing.contains(.github) ? db.dev.sources.github : nil,
                notes: refreshing.contains(.notes) ? db.notesSource : nil)
            return .json(RefreshResponse(refreshing: refreshing, skipped: skipped, sources: sources), status: 202)

        case ("GET", "notifications/*"):
            guard id == db.notificationID, let text = db.notification else { throw .notFound }
            return .json(text)

        default:
            throw .notFound
        }
    }

    func knowledgeRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        guard request.method == "GET" else { throw .notFound }
        guard let response = db.graph else { throw .notFound }
        let id = parts.count > 1 ? parts[1] : ""
        switch Self.shape(parts, words: ["graph", "notes", "search"]) {
        case "graph":
            let space = try request.space()
            guard space != .all else { return .json(response) }
            return .json(Self.filter(response, to: space))

        case "notes/*":
            guard id.wholeMatch(of: /[a-z0-9][a-z0-9._-]{0,199}/) != nil,
                let node = response.graph.nodes.first(where: { $0.id == id })
            else { throw .notFound }
            if let detail = db.noteDetail, detail.note.id == id { return .json(detail) }
            return .json(Self.noteDetail(for: node, in: response.graph))

        case "search":
            guard let q = request.value("q")?.trimmingCharacters(in: .whitespaces), (1...200).contains(q.count) else {
                throw .badRequest(detail: "q is 1 to 200 characters")
            }
            let rawLimit = Int(request.value("limit") ?? "12") ?? -1
            guard (1...30).contains(rawLimit) else { throw .badRequest(detail: "limit is 1 to 30") }
            let space = try request.space()
            let types = Set(request.values("type"))
            let includeExpired = request.value("expired") == "1"
            let words = q.split(separator: " ").map { Self.fold(String($0)) }
            var hits: [KBHitOut] = []
            for node in response.graph.nodes
            where space.contains(node.space) && (types.isEmpty || types.contains(node.type))
                && (includeExpired || !node.expired)
            {
                let haystack = ([node.title, node.id.replacingOccurrences(of: "-", with: " ")] + node.topics)
                    .joined(separator: " ")
                guard let snippet = Self.mark(node.title, words: words) ?? Self.mark(haystack, words: words) else {
                    continue
                }
                let matched = words.filter { Self.fold(haystack).contains($0) }.count
                let score = Double(matched) / Double(max(1, words.count)) * 0.6 + node.weight * 0.4
                hits.append(
                    KBHitOut(
                        id: node.id, title: node.title, type: node.type, space: node.space, expired: node.expired,
                        score: (score * 100).rounded() / 100, snippet: snippet))
            }
            hits.sort { $0.score > $1.score }
            return .json(KBSearchOut(q: q, hits: Array(hits.prefix(rawLimit))))

        default:
            throw .notFound
        }
    }

    // MARK: Helpers

    private func meIndex() throws(APIError) -> Int {
        guard let index = db.devices.firstIndex(where: { $0.isMe && $0.revokedAt == nil }) else { throw .unauthorized }
        return index
    }

    private func me() throws(APIError) -> Device { db.devices[try meIndex()] }

    /// The graph of one space, re-indexed as the server does (§14.4).
    static func filter(_ response: KBGraphResponse, to space: Scope) -> KBGraphResponse {
        var copy = response
        let graph = response.graph
        var map: [Int: Int] = [:]
        var nodes: [KBNode] = []
        for (index, node) in graph.nodes.enumerated() where space.contains(node.space) {
            map[index] = nodes.count
            nodes.append(node)
        }
        copy.graph.nodes = nodes
        copy.graph.links = graph.links.compactMap { link in
            guard let from = map[link.from], let to = map[link.to] else { return nil }
            return KBLink(from: from, to: to)
        }
        copy.graph.similar = graph.similar.compactMap { pair in
            guard let a = map[pair.a], let b = map[pair.b] else { return nil }
            return KBSimilarity(a: a, b: b, score: pair.score)
        }
        let kept = Set(nodes.compactMap(\.cluster))
        copy.graph.clusters = graph.clusters.filter { kept.contains($0.id) }
        copy.graph.counts.notes = nodes.count
        copy.graph.counts.links = copy.graph.links.count
        copy.graph.counts.similar = copy.graph.similar.count
        return copy
    }

    static func noteDetail(for node: KBNode, in graph: KBGraph) -> KBNoteDetailOut {
        guard let index = graph.nodes.firstIndex(where: { $0.id == node.id }) else {
            return KBNoteDetailOut(note: noteOut(node), links: .init(out: [], in: [], missing: []), similar: [], sameTopic: [])
        }
        func ref(_ i: Int) -> NoteRefOut {
            let other = graph.nodes[i]
            return NoteRefOut(id: other.id, title: other.title, type: other.type, space: other.space, expired: other.expired)
        }
        let out = graph.links.filter { $0.from == index }.map { ref($0.to) }
        let incoming = graph.links.filter { $0.to == index }.map { ref($0.from) }
        let similar = graph.similar.filter { $0.a == index || $0.b == index }.sorted { $0.score > $1.score }.prefix(5)
            .map { KBNoteDetailOut.Similar(note: ref($0.a == index ? $0.b : $0.a), score: $0.score) }
        let sameTopic = node.topics.prefix(3).map { topic in
            KBNoteDetailOut.SameTopic(
                topic: topic,
                notes: graph.nodes.indices.filter { $0 != index && graph.nodes[$0].topics.contains(topic) }.prefix(8).map(ref))
        }
        return KBNoteDetailOut(
            note: noteOut(node), links: .init(out: out, in: incoming, missing: []), similar: Array(similar),
            sameTopic: sameTopic)
    }

    private static func noteOut(_ node: KBNode) -> KBNoteOut {
        KBNoteOut(
            id: node.id, title: node.title, type: node.type, space: node.space, trust: node.trust,
            source: node.trust == .agent ? "curator" : "user", root: node.root, folder: node.folder,
            project: node.project, topics: node.topics, created: node.created, validFrom: nil,
            validUntil: node.validUntil, expired: node.expired, rev: node.rev,
            body: "\(node.title).\n\nFiche d'exemple du mode démo : son texte complet vient du serveur.",
            truncated: false)
    }
}

struct DeviceUpdateIn: Decodable {
    var name: String?
    /// `nil` when the field is absent; `.some(nil)` when it is null, which clears it.
    var machine: String??
    var appVersion: String?

    enum CodingKeys: String, CodingKey {
        case name, machine
        case appVersion = "app_version"
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decodeIfPresent(String.self, forKey: .name)
        machine = c.contains(.machine) ? .some(try c.decodeIfPresent(String.self, forKey: .machine)) : nil
        appVersion = try c.decodeIfPresent(String.self, forKey: .appVersion)
    }
}

struct PushRegistrationIn: Decodable {
    var environment: PushEnvironment
}

struct KBHitOut: Encodable {
    var id: String
    var title: String
    var type: String
    var space: Space
    var expired: Bool
    var score: Double
    var snippet: String
}

struct KBSearchOut: Encodable {
    var q: String
    var hits: [KBHitOut]
}

struct NoteRefOut: Encodable {
    var id: String
    var title: String
    var type: String
    var space: Space
    var expired: Bool
}

struct KBNoteOut: Encodable {
    var id: String
    var title: String
    var type: String
    var space: Space
    var trust: KBTrust
    var source: String?
    var root: KBRoot
    var folder: String
    var project: String
    var topics: [String]
    var created: String?
    var validFrom: String?
    var validUntil: String?
    var expired: Bool
    var rev: String
    var body: String
    var truncated: Bool
}

struct KBNoteDetailOut: Encodable {
    struct Links: Encodable {
        var out: [NoteRefOut]
        var `in`: [NoteRefOut]
        var missing: [String]
    }

    struct Similar: Encodable {
        var note: NoteRefOut
        var score: Double
    }

    struct SameTopic: Encodable {
        var topic: String
        var notes: [NoteRefOut]
    }

    var note: KBNoteOut
    var links: Links
    var similar: [Similar]
    var sameTopic: [SameTopic]
}
