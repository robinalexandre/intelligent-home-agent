import Foundation
import HubCore
import HubFixtures
import Testing

@testable import HubAPI

@Suite("A feature's Configure sheet (hub-api.md §2.8)")
struct FeatureSettingsTests {
    @Test("A level 5 list says which rows have a sheet, why others cannot be turned on, and the restart")
    func levelFive() throws {
        let list = try Fixtures.decode(FeatureList.self, from: "features")
        let byName = Dictionary(uniqueKeysWithValues: list.features.map { ($0.name, $0) })
        #expect(list.restart == FeatureRestart(available: true, needed: true))
        let telegram = try #require(byName["telegram"])
        #expect(telegram.kind == .toConnect && telegram.hasConfigure && telegram.hasSwitch && telegram.needsSetup)
        #expect(telegram.neededLine == telegram.configure?.what)
        let ha = try #require(byName["home_assistant"])
        #expect(ha.configure?.configured == true && ha.hasSwitch && !ha.needsSetup)
        #expect(ha.pendingRestart == .showsAfterRestart)
        let kb = try #require(byName["kb"])
        #expect(kb.configure == nil && !kb.hasSwitch && kb.notInApp?.contains("compose/kb.yml") == true)
        #expect(kb.neededLine == kb.notInApp)
        // Push stays set on each device, never a sheet.
        #expect(byName["push"]?.hasConfigure == false)
    }

    @Test("An older hub keeps today's list: no sheet, no restart, the same switches")
    func olderHub() throws {
        let list = try Fixtures.decode(FeatureList.self, from: "features-compat")
        #expect(list.restart == nil)
        #expect(list.features.allSatisfy { $0.configure == nil && $0.notInApp == nil && !$0.hasConfigure })
        let byName = Dictionary(uniqueKeysWithValues: list.features.map { ($0.name, $0) })
        #expect(byName["reminders"]?.hasSwitch == false && byName["car"]?.neededLine == byName["car"]?.missing)
    }

    @Test("The sheets decode every kind; a secret only says whether it is set")
    func sheets() throws {
        let telegram = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-telegram").settings
        #expect(telegram.test && telegram.applies == .restart && !telegram.configured)
        let token = try #require(telegram.fields.first { $0.key == "TELEGRAM_BOT_TOKEN" })
        #expect(token.kind == .secret && token.set == false && token.value == nil && token.required)
        let chats = try #require(telegram.fields.first { $0.key == "TELEGRAM_CHAT_IDS" })
        #expect(chats.kind == .list && chats.item == .number && chats.value == .array([]))

        let ha = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-home-assistant").settings
        let url = try #require(ha.fields.first { $0.key == "HA_URL" })
        #expect(url.kind == .url && url.lan == true && url.from == "app" && url.value == .string("http://192.168.1.5:8123"))
        #expect(ha.fields.first { $0.key == "HA_TOKEN" }?.set == true)

        let connectors = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-connectors").settings
        let servers = try #require(connectors.fields.first)
        #expect(servers.kind == .objects && servers.keyField == "name")
        #expect(servers.fields.map(\.key) == ["name", "label", "url", "token", "writes"])
        #expect(servers.fields.first { $0.key == "writes" }?.choices.map(\.value) == ["off", "confirm"])
    }

    @Test("A kind or a field from a later hub never costs the sheet")
    func lenient() throws {
        let json = #"""
            {"settings": {"name": "x", "what": "w", "fields": [
              {"key": "A", "kind": "colour", "label": "A"},
              {"kind": "text"},
              {"key": "B", "kind": "number", "label": "B", "minimum": null, "maximum": 9}
            ]}}
            """#
        let sheet = try HubJSON.decode(FeatureSheetAnswer.self, from: Data(json.utf8)).settings
        #expect(sheet.fields.map(\.key) == ["A", "B"])
        #expect(sheet.fields[0].kind == .unknown && sheet.fields[1].maximum == 9 && sheet.applies == .restart)
    }

    @Test("The draft sends only what changed; a secret is never read back, nor sent when left as it is")
    func draft() throws {
        let ha = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-home-assistant").settings
        var draft = SheetDraft(sheet: ha)
        #expect(!draft.hasChanges && draft.problems.isEmpty)
        draft.set("HA_URL", .string("http://192.168.1.9:8123"))
        #expect(draft.change == FeatureSheetChange(values: ["HA_URL": .string("http://192.168.1.9:8123")]))
        // The token kept is bound to the old address: it is asked again.
        #expect(draft.secretsToRetype == ["HA_TOKEN"] && draft.problems["HA_TOKEN"] == .retype)
        draft.set("HA_URL", .string("http://192.168.1.5:8123"))
        #expect(!draft.hasChanges && draft.secretsToRetype.isEmpty)
        // Replacing a secret with nothing typed keeps the one set.
        draft.set("HA_TOKEN", .string(""))
        #expect(!draft.hasChanges && draft.isSet(ha.fields[1]))
        draft.set("HA_TOKEN", .string("new-token"))
        #expect(draft.change.values["HA_TOKEN"] == .string("new-token"))
        draft.keep("HA_TOKEN")
        draft.remove("HA_TOKEN")
        #expect(draft.change.remove == ["HA_TOKEN"])
        #expect(draft.problems["HA_TOKEN"] == .required)
    }

    @Test("Required fields, numbers and one of several keys are checked before sending")
    func problems() throws {
        let telegram = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-telegram").settings
        var draft = SheetDraft(sheet: telegram)
        #expect(draft.problems["TELEGRAM_BOT_TOKEN"] == .required && draft.problems["TELEGRAM_CHAT_IDS"] == .required)
        draft.set("TELEGRAM_BOT_TOKEN", .string("123:abc"))
        draft.set("TELEGRAM_CHAT_IDS", .array([.number(42)]))
        #expect(draft.problems.isEmpty)

        let minutes = SheetField(key: "M", kind: .number, label: "M", required: true, value: .number(5), minimum: 1, maximum: 240)
        var numbers = SheetDraft(sheet: FeatureSheet(name: "n", what: "", fields: [minutes]))
        numbers.set("M", .string("999"))
        #expect(numbers.problems["M"] == .range(minimum: 1, maximum: 240))
        numbers.set("M", .string("abc"))
        #expect(numbers.problems["M"] == .number)

        let keys = [
            SheetField(key: "G", kind: .secret, label: "G", set: false),
            SheetField(key: "O", kind: .secret, label: "O", set: false),
        ]
        var pictures = SheetDraft(sheet: FeatureSheet(name: "p", what: "", oneOf: ["G", "O"], fields: keys))
        #expect(pictures.problems["G"] == .oneOf)
        pictures.set("O", .string("sk-1"))
        #expect(pictures.problems.isEmpty)
    }

    @Test("An item of a list of forms keeps its token: left out of what is sent")
    func objectsKeepSecrets() throws {
        let connectors = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-connectors").settings
        var draft = SheetDraft(sheet: connectors)
        let kept: JSONValue = .object(["name": .string("bank"), "url": .string("https://mcp.example.com/mcp"), "token": .object(["set": .bool(true)])])
        let added: JSONValue = .object(["name": .string("crm"), "url": .string("https://crm.example.com/mcp"), "token": .string("tk-1")])
        draft.set("MCP_SERVERS", .array([kept, added]))
        let sent = try #require(draft.change.values["MCP_SERVERS"]?.items)
        #expect(sent[0] == .object(["name": .string("bank"), "url": .string("https://mcp.example.com/mcp")]))
        #expect(sent[1] == added)
    }

    @Test("Routes: the sheet, the change, the test and the restart, in the app's language")
    func routes() throws {
        let sheet = Routes.Features.settings("home_assistant")
        #expect(sheet.routeDescription == "GET /features/home_assistant/settings" && query(sheet)["lang"] != nil)
        let save = Routes.Features.saveSettings("telegram", FeatureSheetChange(values: ["TELEGRAM_BOT_TOKEN": .string("t")], remove: ["X"]))
        #expect(save.routeDescription == "PUT /features/telegram/settings")
        let body = bodyObject(save.body)
        #expect((body["values"] as? [String: Any])?["TELEGRAM_BOT_TOKEN"] as? String == "t" && body["remove"] as? [String] == ["X"])
        #expect(Routes.Features.test("telegram", values: [:]).routeDescription == "POST /features/telegram/test")
        #expect(Routes.Features.restart().routeDescription == "POST /restart")
    }

    @Test("Every request says the app's language, so the server's errors come in it")
    func acceptLanguage() async throws {
        let transport = StubTransport([.init(status: 422, json: #"{"detail": "Choisis une des propositions.", "code": "invalid", "field": "HOSTING_PROVIDER"}"#)])
        let client = makeClient(transport)
        do {
            _ = try await client.send(Routes.Features.saveSettings("hosting", FeatureSheetChange(values: ["HOSTING_PROVIDER": .string("aws")])))
            Issue.record("expected a 422")
        } catch {
            #expect(error.problem(on: "HOSTING_PROVIDER") == "Choisis une des propositions.")
        }
        let request = try #require(await transport.last)
        #expect(request.value(forHTTPHeaderField: "Accept-Language") == HubLanguage.code)
    }

    @Test("The demo's sheet keeps a secret as set, never serves it, and refuses the server's own address")
    func mock() async throws {
        let client = fixedMock()
        let before = try await client.send(Routes.Features.settings("telegram")).settings
        #expect(before.fields.first?.set == false)
        let saved = try await client.send(
            Routes.Features.saveSettings("telegram", FeatureSheetChange(values: [
                "TELEGRAM_BOT_TOKEN": .string("123:secret-token"), "TELEGRAM_CHAT_IDS": .array([.number(42)]),
            ])))
        #expect(saved.settings.configured && saved.feature.configure?.configured == true)
        #expect(saved.settings.fields.first?.set == true && saved.settings.fields.first?.value == nil)
        let raw = try await client.perform(Routes.Features.settings("telegram").descriptor)
        #expect(!String(decoding: raw.body, as: UTF8.self).contains("secret-token"))
        do {
            _ = try await client.send(
                Routes.Features.saveSettings("home_assistant", FeatureSheetChange(values: ["HA_URL": .string("http://127.0.0.1:8123")])))
            Issue.record("expected a 422")
        } catch {
            #expect(error.problem(on: "HA_URL")?.contains("127.0.0.1") == true)
        }
        let tested = try await client.send(Routes.Features.test("telegram", values: [:]))
        #expect(tested.ok)
        _ = try await client.send(Routes.Features.restart())
    }
}
