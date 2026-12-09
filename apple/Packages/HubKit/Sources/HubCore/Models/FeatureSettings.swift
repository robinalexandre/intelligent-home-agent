import Foundation

/// What a feature's row says of its Configure sheet (hub-api.md §2.5, API level 5): what it
/// needs in one line, whether that is there, and how a change applies.
public struct FeatureConfigure: Codable, Hashable, Sendable {
    public var what: String
    public var configured: Bool
    /// False when the server's image lacks the part it needs: the row says `not_in_app` instead.
    public var available: Bool
    public var test: Bool
    public var applies: Applies

    public init(what: String, configured: Bool, available: Bool = true, test: Bool = false, applies: Applies = .restart) {
        self.what = what
        self.configured = configured
        self.available = available
        self.test = test
        self.applies = applies
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        what = try container.text(.what)
        configured = (try? container.decodeIfPresent(Bool.self, forKey: .configured)) ?? false
        available = (try? container.decodeIfPresent(Bool.self, forKey: .available)) ?? true
        test = (try? container.decodeIfPresent(Bool.self, forKey: .test)) ?? false
        applies = (try? container.decodeIfPresent(Applies.self, forKey: .applies)) ?? .restart
    }

    public enum Applies: String, LenientEnum {
        /// At once, for the next request.
        case live
        /// At the server's next start.
        case restart
        case unknown

        public static let unknownValue = Applies.unknown
    }
}

/// Whether something waits for the server's next start, and whether the app may restart it.
public struct FeatureRestart: Codable, Hashable, Sendable {
    public var available: Bool
    public var needed: Bool

    public init(available: Bool, needed: Bool) {
        self.available = available
        self.needed = needed
    }
}

/// A feature's Configure sheet, as the server describes it (`GET /features/{name}/settings`,
/// hub-api.md §2.8): the app draws it without knowing any feature by itself.
public struct FeatureSheet: Codable, Hashable, Sendable {
    public var name: String
    public var what: String
    public var configured: Bool
    public var available: Bool
    public var test: Bool
    public var applies: FeatureConfigure.Applies
    /// Keys of which at least one must stay set (two providers of pictures).
    public var oneOf: [String]
    public var fields: [SheetField]

    public init(
        name: String, what: String, configured: Bool = false, available: Bool = true, test: Bool = false,
        applies: FeatureConfigure.Applies = .restart, oneOf: [String] = [], fields: [SheetField]
    ) {
        self.name = name
        self.what = what
        self.configured = configured
        self.available = available
        self.test = test
        self.applies = applies
        self.oneOf = oneOf
        self.fields = fields
    }

    enum CodingKeys: String, CodingKey {
        case name, what, configured, available, test, applies, fields
        case oneOf = "one_of"
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        name = try container.text(.name)
        what = try container.text(.what)
        configured = (try? container.decodeIfPresent(Bool.self, forKey: .configured)) ?? false
        available = (try? container.decodeIfPresent(Bool.self, forKey: .available)) ?? true
        test = (try? container.decodeIfPresent(Bool.self, forKey: .test)) ?? false
        applies = (try? container.decodeIfPresent(FeatureConfigure.Applies.self, forKey: .applies)) ?? .restart
        oneOf = (try? container.decodeIfPresent([String].self, forKey: .oneOf)) ?? []
        fields = SheetField.lenientList(try? container.decodeIfPresent([JSONValue].self, forKey: .fields))
    }
}

/// One setting of a sheet. Every key but `key`, `kind` and `label` is optional: a newer server's
/// field this build does not know reads as `.unknown` and is shown as such, never a crash.
public struct SheetField: Codable, Hashable, Sendable, Identifiable {
    public var key: String
    public var kind: Kind
    public var label: String
    public var help: String?
    public var required: Bool
    /// Where the value comes from: `app`, `server` (its `.env`) or nil when unset.
    public var from: String?
    /// A secret (and a sign-in): whether it is set. A secret never has a `value`.
    public var set: Bool?
    public var value: JSONValue?
    public var placeholder: String?
    public var choices: [SheetChoice]
    public var minimum: Int?
    public var maximum: Int?
    /// On the home network: a private address is fine. `nil` where the hub says nothing.
    public var lan: Bool?
    /// A list's item kind.
    public var item: Kind?
    /// A list of small forms: the sub-field naming each item, and the sub-fields.
    public var keyField: String?
    public var fields: [SheetField]
    /// A sign-in made on another screen of the app (`accounts`).
    public var target: String?
    /// A list of connectors whose items the server signs in from the app (hub-api.md §2.10, API
    /// level 7): each item then says `signed_in`.
    public var offersSignIn: Bool

    public var id: String { key }

    public init(
        key: String, kind: Kind, label: String, help: String? = nil, required: Bool = false, from: String? = nil,
        set: Bool? = nil, value: JSONValue? = nil, placeholder: String? = nil, choices: [SheetChoice] = [],
        minimum: Int? = nil, maximum: Int? = nil, lan: Bool? = nil, item: Kind? = nil, keyField: String? = nil,
        fields: [SheetField] = [], target: String? = nil, offersSignIn: Bool = false
    ) {
        self.offersSignIn = offersSignIn
        self.key = key
        self.kind = kind
        self.label = label
        self.help = help
        self.required = required
        self.from = from
        self.set = set
        self.value = value
        self.placeholder = placeholder
        self.choices = choices
        self.minimum = minimum
        self.maximum = maximum
        self.lan = lan
        self.item = item
        self.keyField = keyField
        self.fields = fields
        self.target = target
    }

    enum CodingKeys: String, CodingKey {
        case key, kind, label, help, required, from, set, value, placeholder, choices, minimum, maximum, lan, item
        case fields, target
        case keyField = "key_field"
        case offersSignIn = "sign_in"
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        key = try container.decode(String.self, forKey: .key)
        kind = (try? container.decodeIfPresent(Kind.self, forKey: .kind)) ?? .unknown
        label = (try? container.decodeIfPresent(String.self, forKey: .label)) ?? key
        help = try? container.decodeIfPresent(String.self, forKey: .help)
        required = (try? container.decodeIfPresent(Bool.self, forKey: .required)) ?? false
        from = try? container.decodeIfPresent(String.self, forKey: .from)
        set = try? container.decodeIfPresent(Bool.self, forKey: .set)
        value = try? container.decodeIfPresent(JSONValue.self, forKey: .value)
        placeholder = try? container.decodeIfPresent(String.self, forKey: .placeholder)
        choices = (try? container.decodeIfPresent([SheetChoice].self, forKey: .choices)) ?? []
        minimum = try? container.decodeIfPresent(Int.self, forKey: .minimum)
        maximum = try? container.decodeIfPresent(Int.self, forKey: .maximum)
        lan = try? container.decodeIfPresent(Bool.self, forKey: .lan)
        item = try? container.decodeIfPresent(Kind.self, forKey: .item)
        keyField = try? container.decodeIfPresent(String.self, forKey: .keyField)
        fields = Self.lenientList(try? container.decodeIfPresent([JSONValue].self, forKey: .fields))
        target = try? container.decodeIfPresent(String.self, forKey: .target)
        offersSignIn = (try? container.decodeIfPresent(Bool.self, forKey: .offersSignIn)) ?? false
    }

    /// Written back as the hub sends it: what it leaves out stays out.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(key, forKey: .key)
        try container.encode(kind, forKey: .kind)
        try container.encode(label, forKey: .label)
        try container.encodeIfPresent(help, forKey: .help)
        try container.encode(required, forKey: .required)
        try container.encodeIfPresent(from, forKey: .from)
        try container.encodeIfPresent(set, forKey: .set)
        try container.encodeIfPresent(value, forKey: .value)
        try container.encodeIfPresent(placeholder, forKey: .placeholder)
        if !choices.isEmpty { try container.encode(choices, forKey: .choices) }
        try container.encodeIfPresent(minimum, forKey: .minimum)
        try container.encodeIfPresent(maximum, forKey: .maximum)
        try container.encodeIfPresent(lan, forKey: .lan)
        try container.encodeIfPresent(item, forKey: .item)
        try container.encodeIfPresent(keyField, forKey: .keyField)
        if !fields.isEmpty { try container.encode(fields, forKey: .fields) }
        try container.encodeIfPresent(target, forKey: .target)
        if offersSignIn { try container.encode(true, forKey: .offersSignIn) }
    }

    /// The fields that decode; one this build cannot read is left out rather than the sheet.
    static func lenientList(_ raw: [JSONValue]?) -> [SheetField] {
        (raw ?? []).compactMap { try? $0.decode(as: SheetField.self) }
    }

    public enum Kind: String, LenientEnum {
        case text, url, number, choice, toggle, secret, host, list, objects
        case signIn = "sign_in"
        case unknown

        public static let unknownValue = Kind.unknown
    }

    /// The label of a choice's value, or the value itself.
    public func choiceLabel(_ value: String) -> String {
        choices.first { $0.value == value }?.label ?? value
    }
}

public struct SheetChoice: Codable, Hashable, Sendable, Identifiable {
    public var value: String
    public var label: String
    public var id: String { value }

    public init(value: String, label: String) {
        self.value = value
        self.label = label
    }
}

public struct FeatureSheetAnswer: Codable, Hashable, Sendable {
    public var settings: FeatureSheet

    public init(settings: FeatureSheet) {
        self.settings = settings
    }
}

/// What `PUT /features/{name}/settings` answers: the feature's row and its sheet as they stand.
public struct FeatureSheetSaved: Codable, Hashable, Sendable {
    public var feature: FeatureState
    public var settings: FeatureSheet

    public init(feature: FeatureState, settings: FeatureSheet) {
        self.feature = feature
        self.settings = settings
    }
}

/// The body of `PUT /features/{name}/settings` and `POST /features/{name}/test`: only what
/// changed; a secret is sent once, when typed, and never read back.
public struct FeatureSheetChange: Codable, Hashable, Sendable {
    public var values: [String: JSONValue]
    public var remove: [String]

    public init(values: [String: JSONValue] = [:], remove: [String] = []) {
        self.values = values
        self.remove = remove
    }

    public var isEmpty: Bool { values.isEmpty && remove.isEmpty }
}

public struct FeatureTestRequest: Codable, Hashable, Sendable {
    public var values: [String: JSONValue]

    public init(values: [String: JSONValue]) {
        self.values = values
    }
}

public struct FeatureTestResult: Codable, Hashable, Sendable {
    public var ok: Bool
    public var message: String

    public init(ok: Bool, message: String) {
        self.ok = ok
        self.message = message
    }
}

public struct RestartAnswer: Codable, Hashable, Sendable {
    public var restarting: Bool

    public init(restarting: Bool = true) {
        self.restarting = restarting
    }
}

// MARK: The sheet being edited

/// What the user changed in a sheet, checked before it is sent: required fields, numbers in
/// their range. The server checks everything again and names the field it refuses.
public struct SheetDraft: Hashable, Sendable {
    public private(set) var sheet: FeatureSheet
    /// New values by key; a secret's is the text typed.
    public private(set) var edits: [String: JSONValue] = [:]
    /// Keys to blank (a secret removed).
    public private(set) var removed: Set<String> = []

    public init(sheet: FeatureSheet) {
        self.sheet = sheet
    }

    public enum Problem: Hashable, Sendable {
        case required
        case number
        case range(minimum: Int?, maximum: Int?)
        case oneOf
        /// The address changed: the key kept is the old address's, type it again.
        case retype
    }

    public var hasChanges: Bool { !change.isEmpty }

    /// A kept secret is bound to its address on the server (feature_settings.py): a new
    /// address needs the key typed again, or the server answers `422` on the secret's field.
    public static let boundSecrets: [String: String] = [
        "HA_URL": "HA_TOKEN",
        "NTFY_URL": "NTFY_TOKEN",
        "ROUTER_URL": "ROUTER_PASSWORD",
        "HUE_BRIDGE_URL": "HUE_APP_KEY",
        "HOSTING_PROVIDER": "HOSTING_API_TOKEN",
    ]

    /// The secrets kept that a changed address asks to type again.
    public var secretsToRetype: Set<String> {
        var keys: Set<String> = []
        for (address, secret) in Self.boundSecrets where edits[address] != nil {
            guard let field = sheet.fields.first(where: { $0.key == secret }), field.set == true else { continue }
            if case .string(let typed)? = edits[secret], !typed.isEmpty { continue }
            if removed.contains(secret) { continue }
            keys.insert(secret)
        }
        return keys
    }

    /// The value as it would be saved: edited, removed, or as the server has it.
    public func value(_ field: SheetField) -> JSONValue? {
        if removed.contains(field.key) { return nil }
        return edits[field.key] ?? field.value
    }

    /// Whether a secret is set once saved.
    public func isSet(_ field: SheetField) -> Bool {
        if removed.contains(field.key) { return false }
        if case .string(let typed)? = edits[field.key] { return !typed.isEmpty || field.set == true }
        return field.set == true
    }

    public mutating func set(_ key: String, _ value: JSONValue) {
        removed.remove(key)
        if let field = sheet.fields.first(where: { $0.key == key }), field.kind != .secret, field.value == value {
            edits[key] = nil
        } else {
            edits[key] = value
        }
    }

    /// A secret typed again is forgotten: the one set stays.
    public mutating func keep(_ key: String) {
        edits[key] = nil
        removed.remove(key)
    }

    public mutating func remove(_ key: String) {
        edits[key] = nil
        removed.insert(key)
    }

    /// Once saved, the server's sheet becomes the new starting point.
    public mutating func saved(as sheet: FeatureSheet) {
        self = SheetDraft(sheet: sheet)
    }

    public var change: FeatureSheetChange {
        var values: [String: JSONValue] = [:]
        for (key, value) in edits {
            guard let field = sheet.fields.first(where: { $0.key == key }) else { continue }
            if field.kind == .secret, case .string(let typed) = value, typed.trimmingCharacters(in: .whitespaces).isEmpty {
                continue
            }
            values[key] = field.kind == .objects ? Self.withoutKeptSecrets(value, field: field) : value
        }
        return FeatureSheetChange(values: values, remove: removed.sorted())
    }

    /// An item of a list of forms reads its secret as `{"set": true}`: left out, the server keeps it.
    static func withoutKeptSecrets(_ value: JSONValue, field: SheetField) -> JSONValue {
        guard case .array(let items) = value else { return value }
        let secrets = Set(field.fields.filter { $0.kind == .secret }.map(\.key))
        return .array(
            items.map { item in
                guard case .object(var object) = item else { return item }
                // What the server says of a sign-in is read, never sent: the server keeps it.
                object[ConnectorSignedIn.key] = nil
                for key in secrets {
                    if case .object = object[key] { object[key] = nil }
                    if case .string(let text)? = object[key], text.isEmpty { object[key] = nil }
                }
                return .object(object)
            })
    }

    /// What is wrong before sending, by key.
    public var problems: [String: Problem] {
        var found: [String: Problem] = [:]
        for field in sheet.fields {
            switch field.kind {
            case .secret:
                if field.required && !isSet(field) { found[field.key] = .required }
            case .number:
                guard let value = value(field) else {
                    if field.required { found[field.key] = .required }
                    continue
                }
                let number: Double? =
                    switch value {
                    case .number(let n): n
                    case .string(let text): Double(text.trimmingCharacters(in: .whitespaces))
                    default: nil
                    }
                guard let number, number.rounded() == number else {
                    if case .string(let text) = value, text.trimmingCharacters(in: .whitespaces).isEmpty {
                        if field.required { found[field.key] = .required }
                    } else {
                        found[field.key] = .number
                    }
                    continue
                }
                if let minimum = field.minimum, Int(number) < minimum {
                    found[field.key] = .range(minimum: field.minimum, maximum: field.maximum)
                }
                if let maximum = field.maximum, Int(number) > maximum {
                    found[field.key] = .range(minimum: field.minimum, maximum: field.maximum)
                }
            case .text, .url, .host, .choice:
                if field.required && Self.isBlank(value(field)) { found[field.key] = .required }
            case .list, .objects:
                if field.required, case .array(let items)? = value(field), items.isEmpty { found[field.key] = .required }
                if field.required && value(field) == nil { found[field.key] = .required }
            case .toggle, .signIn, .unknown:
                break
            }
        }
        for key in secretsToRetype { found[key] = .retype }
        if !sheet.oneOf.isEmpty {
            let fields = sheet.fields.filter { sheet.oneOf.contains($0.key) }
            let any = fields.contains { $0.kind == .secret ? isSet($0) : !Self.isBlank(value($0)) }
            if !any, let first = sheet.oneOf.first, found[first] == nil { found[first] = .oneOf }
        }
        return found
    }

    public static func isBlank(_ value: JSONValue?) -> Bool {
        switch value {
        case nil, .null?: true
        case .string(let text)?: text.trimmingCharacters(in: .whitespaces).isEmpty
        default: false
        }
    }
}

extension JSONValue {
    /// A text field's value as the field shows it.
    public var text: String {
        switch self {
        case .string(let text): text
        case .number(let number): number.rounded() == number ? String(Int(number)) : String(number)
        case .bool(let flag): flag ? "true" : "false"
        case .null, .array, .object: ""
        }
    }

    public var items: [JSONValue] {
        if case .array(let items) = self { return items }
        return []
    }
}
