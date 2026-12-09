import Foundation
import HubFixtures

/// The demo in the app's language. The fixtures and the mock's own sentences are written as they
/// came, part French, part English; `Tests/Fixtures/demo-words/<language>.json` holds each of
/// those strings as that language says it, and the mock swaps them as it loads. With no language
/// (tests, previews, UI tests) the fixtures are served as written.
struct MockWords: Sendable {
    private var text: [String: String] = [:]
    private var topics: [String: String] = [:]
    private var originals: [String: String] = [:]

    /// The fixtures as written.
    static let asWritten = MockWords()

    private init() {}

    /// `zh-Hans-CN` falls back to `zh-Hans`, then `zh`; a language without a table is served as written.
    init(language: String?) {
        guard let language else { return }
        var parts = language.split(separator: "-").map(String.init)
        var data: Data?
        while !parts.isEmpty, data == nil {
            data = Fixtures.demoWords(parts.joined(separator: "-"))
            parts.removeLast()
        }
        guard let data, let table = try? JSONDecoder().decode(Table.self, from: data) else { return }
        text = table.text
        topics = table.topics
        originals = Dictionary(table.text.map { ($1, $0) }, uniquingKeysWith: { first, _ in first })
    }

    private struct Table: Decodable {
        var text: [String: String]
        var topics: [String: String]
    }

    var isAsWritten: Bool { text.isEmpty }

    func callAsFunction(_ source: String) -> String {
        text[source] ?? source
    }

    /// A sentence with `%@` holes, filled in order.
    func callAsFunction(_ template: String, _ arguments: String...) -> String {
        var result = ""
        var remaining = arguments[...]
        var rest = self(template)[...]
        while let hole = rest.range(of: "%@") {
            result += rest[..<hole.lowerBound]
            result += remaining.popFirst() ?? ""
            rest = rest[hole.upperBound...]
        }
        return result + rest
    }

    /// The string as the fixtures wrote it, for the mock's rules that read words (the day's advice).
    func original(of shown: String) -> String {
        originals[shown] ?? shown
    }

    /// Keys whose values the app or the mock match on, never shown as written.
    private static let structural: Set<String> = [
        "id", "rev", "kind", "type", "root", "state", "status", "vote", "reason", "space", "tool", "role", "scope",
        "sha256", "mimetype", "cluster", "project", "every", "waiting_code", "tone", "host",
    ]

    /// A fixture's JSON with its shown strings in the language.
    func json(_ source: String) -> String {
        guard !isAsWritten, let data = source.data(using: .utf8),
            let value = try? JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed])
        else { return source }
        let swapped = swap(value, key: nil)
        guard let out = try? JSONSerialization.data(withJSONObject: swapped, options: [.fragmentsAllowed, .withoutEscapingSlashes])
        else { return source }
        return String(decoding: out, as: UTF8.self)
    }

    private func swap(_ value: Any, key: String?) -> Any {
        switch value {
        case let object as [String: Any]:
            return object.reduce(into: [String: Any]()) { $0[$1.key] = swap($1.value, key: $1.key) }
        case let array as [Any]:
            return array.map { swap($0, key: key) }
        case let string as String:
            if key == "topics" || key == "topic" { return topics[string] ?? string }
            if let key, Self.structural.contains(key) { return string }
            return text[string] ?? string
        default:
            return value
        }
    }
}
