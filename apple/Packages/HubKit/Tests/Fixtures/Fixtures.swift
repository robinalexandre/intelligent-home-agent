import Foundation
import HubCore

/// The API's answers on invented data, written by `make_fixtures.py` from the real server
/// routes, for `MockHubClient`, previews, UI tests and screenshots. The clock of the data is
/// `Fixtures.now`, 2026-11-26 14:30 UTC (15:30 in Paris, a Thursday): mock mode calls
/// `pinClock()` first, so every age, due state and "today" reads that instant. The
/// `*-stale` fixtures were answered three days later (`staleNow`).
public enum Fixtures {
    public static let now = Date(timeIntervalSince1970: 1_795_703_400)
    public static let staleNow = now.addingTimeInterval(3 * 86_400)
    public static let timeZone = TimeZone(identifier: "Europe/Paris")!
    public static let today = LocalDay(year: 2026, month: 11, day: 26)

    /// Pins `HubClock` to `now`.
    public static func pinClock() {
        HubClock.pin(at: now)
    }

    /// Every response, by its file name without `.json`.
    public static var names: [String] {
        let urls = Bundle.module.urls(forResourcesWithExtension: "json", subdirectory: "responses") ?? []
        return urls.map { $0.deletingPathExtension().lastPathComponent }.sorted()
    }

    public static func data(_ name: String) throws -> Data {
        guard let url = Bundle.module.url(forResource: name, withExtension: "json", subdirectory: "responses") else {
            throw Missing(name: "responses/\(name).json")
        }
        return try Data(contentsOf: url)
    }

    public static func decode<T: Decodable>(_ type: T.Type, from name: String) throws -> T {
        try HubJSON.decode(type, from: data(name))
    }

    /// A guide image (`GET /images/<name>`).
    public static func image(_ name: String) throws -> Data {
        try file(name, in: "images")
    }

    /// A meal photo (`GET /meal-photos/<name>`).
    public static func mealPhoto(_ name: String) throws -> Data {
        try file(name, in: "meal-photos")
    }

    /// A file of the chat by its sha256 (`GET /chat/files/<sha256>`): the demo's voice notes.
    public static func chatFile(_ sha256: String) throws -> Data {
        try file(sha256, in: "chat-files")
    }

    /// The demo's words in a language (`demo-words/<language>.json`): every fixture string and
    /// the mock's own sentences, as that language says them. Nil for a language without a table.
    public static func demoWords(_ language: String) -> Data? {
        try? file("\(language).json", in: "demo-words")
    }

    /// The languages `demoWords` has a table for.
    public static var demoLanguages: [String] {
        let urls = Bundle.module.urls(forResourcesWithExtension: "json", subdirectory: "demo-words") ?? []
        return urls.map { $0.deletingPathExtension().lastPathComponent }.sorted()
    }

    private static func file(_ name: String, in folder: String) throws -> Data {
        let url = Bundle.module.resourceURL?.appending(path: folder).appending(path: name)
        guard let url, FileManager.default.fileExists(atPath: url.path) else {
            throw Missing(name: "\(folder)/\(name)")
        }
        return try Data(contentsOf: url)
    }

    public struct Missing: Error, CustomStringConvertible {
        public let name: String
        public var description: String { "No fixture \(name)" }
    }
}

extension Fixtures {
    public static var overview: Overview { get throws { try decode(Overview.self, from: "overview") } }
    public static var dev: DevActivity { get throws { try decode(DevActivity.self, from: "dev") } }
    public static var reminders: RemindersResponse { get throws { try decode(RemindersResponse.self, from: "reminders") } }
    public static var handoffs: HandoffsResponse { get throws { try decode(HandoffsResponse.self, from: "handoffs") } }
    public static var tasks: TasksResponse { get throws { try decode(TasksResponse.self, from: "tasks") } }
    public static var sessions: SessionsPage { get throws { try decode(SessionsPage.self, from: "sessions") } }
    public static var guides: GuidesResponse { get throws { try decode(GuidesResponse.self, from: "guides") } }
    public static var logs: LogsPeriod { get throws { try decode(LogsPeriod.self, from: "logs") } }
    public static var meals: MealsDay { get throws { try decode(MealsDay.self, from: "meals") } }
    public static var devices: DevicesResponse { get throws { try decode(DevicesResponse.self, from: "devices") } }
    public static var settings: HubSettings { get throws { try decode(HubSettings.self, from: "settings") } }
}
