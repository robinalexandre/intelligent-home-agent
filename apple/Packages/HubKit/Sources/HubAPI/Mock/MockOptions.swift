import Foundation
import HubCore
import HubFixtures
import os

/// How the mock behaves: which data it serves and how the network around it acts.
///
/// The app reads these from its launch arguments, so a screenshot or a UI test can start on
/// any state of DESIGN §10 without a server.
public struct MockOptions: Sendable, Hashable {
    public enum Scenario: String, Sendable, Hashable, CaseIterable {
        /// The fixtures: a busy Thursday afternoon.
        case standard
        /// Every list empty: the empty states.
        case empty
        /// No network: cached screens with the offline banner, offline-without-cache empty states.
        case offline
        /// Every `GET` fails with `502 upstream`: the per-source failure rows.
        case failing
        /// Every request answers `401`: the unpaired banner.
        case unpaired
    }

    public enum Clock: Sendable, Hashable {
        /// The fixtures are moved so that their "now" is the real now: ages read "il y a 4 min".
        case live
        /// The fixtures moved to that instant, and time stands still there. At `Fixtures.now`
        /// (what `-HubMockClock fixed` and tests use) they are served as written.
        case fixed(Date)
    }

    public var scenario: Scenario
    public var latency: Duration
    public var clock: Clock
    /// Routes that fail, the last matching rule winning.
    public var failures: [MockFailure]
    /// The demo a person chose on the first screen ("Essayer la démo"), as opposed to the
    /// `-HubMock 1` of screenshots and tests: the app labels it and offers a way out.
    public var isDemo: Bool
    /// The language the demo content speaks (`MockWords`): `fr`, `en`, `es`, `zh-Hans`. Nil serves
    /// the fixtures as written, which tests and previews read.
    public var language: String?
    /// Whether the mock starts with a session planned an hour from now (`soonSlot`); without
    /// one, Aujourd'hui never offers the next session.
    public var plansWorkout: Bool

    public init(
        scenario: Scenario = .standard, latency: Duration = .zero, clock: Clock = .live, failures: [MockFailure] = [],
        isDemo: Bool = false, language: String? = nil, plansWorkout: Bool = true
    ) {
        self.scenario = scenario
        self.latency = latency
        self.clock = clock
        self.failures = failures
        self.isDemo = isDemo
        self.language = language
        self.plansWorkout = plansWorkout
    }

    /// The app's own language (`Bundle.main`), the one its screens are shown in.
    public static var appLanguage: String? { Bundle.main.preferredLocalizations.first }

    /// What the app runs: the demo the person chose speaks the app's language, and so does
    /// `-HubMockLanguage app`.
    public func resolvingLanguage(app: String? = MockOptions.appLanguage) -> MockOptions {
        var options = self
        if language == "app" || (language == nil && isDemo) { options.language = app }
        return options
    }

    /// For tests: the fixtures as written, no latency.
    public static let fixed = MockOptions(clock: .fixed(Fixtures.now))

    /// For previews and screenshots: the fixtures moved to now, a short realistic latency.
    public static let preview = MockOptions(latency: .milliseconds(250))

    /// The demo mode of App Review and of anyone without a hub: the fixtures moved to now.
    public static let demo = MockOptions(latency: .milliseconds(250), isDemo: true)
}

/// Requests matching `pattern` (`"GET /dev"`, `"POST /reminders/*/done"`, `*` for one segment
/// or the method) answer `error`, through the same envelope as the hub's own answers.
public struct MockFailure: Sendable, Hashable {
    public var pattern: String
    public var error: APIError

    public init(_ pattern: String, _ error: APIError = .upstream(detail: "mock failure")) {
        self.pattern = pattern
        self.error = error
    }

    /// `GET /dev`, or `PUT /reminders/*=changed_elsewhere`: an API `code` (`docs/hub-api.md` §1.1),
    /// or a bare status such as `503` for the reverse proxy answering while the agent restarts.
    /// With no code the route fails with `502 upstream`. Nil for a code the mock does not know.
    public init?(rule: String) {
        let parts = rule.split(separator: "=", maxSplits: 1).map { $0.trimmingCharacters(in: .whitespaces) }
        guard let pattern = parts.first, !pattern.isEmpty else { return nil }
        guard parts.count == 2 else {
            self.init(pattern)
            return
        }
        guard let error = Self.error(code: parts[1]) else { return nil }
        self.init(pattern, error)
    }

    public static let codes = [
        "bad_request", "unauthorized", "forbidden", "not_found", "runs_by_itself", "host_unreachable", "host_refused",
        "name_taken", "gap", "changed_elsewhere", "too_large", "invalid", "rate_limited", "upstream", "disabled",
    ]

    static func error(code: String) -> APIError? {
        let detail = "mock failure"
        if let status = Int(code) {
            return (400...599).contains(status) ? .server(status: status, code: nil, detail: nil) : nil
        }
        switch code.lowercased() {
        case "bad_request": return .badRequest(detail: detail)
        case "unauthorized": return .unauthorized
        case "forbidden": return .forbidden
        case "not_found": return .notFound
        case "runs_by_itself": return .runsByItself
        case "host_unreachable": return .hostUnreachable
        case "host_refused": return .hostRefused(detail: "Not ready to merge: GitHub shows it waiting for a review.")
        case "name_taken": return .nameTaken
        case "gap": return .gap(expectedFromLine: 0)
        // The mock fills `current` with the item the request names.
        case "changed_elsewhere": return .changedElsewhere(current: nil)
        case "too_large": return .tooLarge
        case "invalid": return .invalid(field: nil, detail: detail)
        case "rate_limited": return .rateLimited(retryAfter: .seconds(60))
        case "upstream": return .upstream(detail: detail)
        case "disabled": return .disabled(detail: detail)
        default: return nil
        }
    }
}

/// What the app runs against, from its launch arguments (ARCHITECTURE §6, §9.2).
public enum HubMode: Sendable, Hashable {
    case live
    case mock(MockOptions)

    /// `-HubMock 1` starts on the mock. Optional, in mock mode only:
    /// `-HubMockScenario standard|empty|offline|failing|unpaired` (any case), `-HubMockLatency <ms>`,
    /// `-HubMockClock live|fixed`, `-HubMockFail "GET /dev,PUT /reminders/*=changed_elsewhere,POST /meals=413"`
    /// (see `MockFailure(rule:)`), `-HubMockLanguage fr|en|es|zh-Hans|app` (the demo content in that
    /// language, `app` for the app's own; unset, as written), `-HubMockWorkoutSchedule soon|none` (a
    /// session planned an hour from now, the default, or none). Screenshots meant to be compared use `-HubMockClock fixed`: with the
    /// live clock they depend on the hour of the run. A value the mock does not know, a key with no
    /// value and a key in the wrong case (keys are case-sensitive) are logged and ignored.
    public static func from(arguments: [String]) -> HubMode {
        let (mode, warnings) = resolve(arguments: arguments)
        for warning in warnings { logger.error("\(warning, privacy: .public)") }
        return mode
    }

    static let keys = [
        "HubMock", "HubMockScenario", "HubMockLatency", "HubMockClock", "HubMockFail", "HubMockLanguage",
        "HubMockWorkoutSchedule",
    ]

    /// `from(arguments:)` with the warnings it logs, for tests.
    static func resolve(arguments: [String]) -> (mode: HubMode, warnings: [String]) {
        var warnings: [String] = []
        for argument in arguments where argument.hasPrefix("-") && !keys.contains(String(argument.dropFirst())) {
            if let key = keys.first(where: { $0.lowercased() == argument.dropFirst().lowercased() }) {
                warnings.append("\(argument): ignored, the key is -\(key)")
            }
        }
        for key in keys where arguments.contains("-\(key)") && value(key, in: arguments) == nil {
            warnings.append("-\(key): no value, ignored")
        }
        guard let flag = value("HubMock", in: arguments) else {
            if keys.dropFirst().contains(where: { value($0, in: arguments) != nil }) {
                warnings.append("-HubMock* options ignored without -HubMock 1")
            }
            return (.live, warnings)
        }
        guard ["1", "yes", "true"].contains(flag.lowercased()) else {
            if !["0", "no", "false"].contains(flag.lowercased()) { warnings.append("-HubMock \(flag): expected 1 or 0") }
            return (.live, warnings)
        }
        var options = MockOptions.preview
        if let raw = value("HubMockScenario", in: arguments) {
            if let scenario = MockOptions.Scenario(rawValue: raw.lowercased()) {
                options.scenario = scenario
            } else {
                let known = MockOptions.Scenario.allCases.map(\.rawValue).joined(separator: ", ")
                warnings.append("-HubMockScenario \(raw): unknown, using standard (known: \(known))")
            }
        }
        if let raw = value("HubMockLatency", in: arguments) {
            if let milliseconds = Int(raw), milliseconds >= 0 {
                options.latency = .milliseconds(milliseconds)
            } else {
                warnings.append("-HubMockLatency \(raw): expected milliseconds")
            }
        }
        if let raw = value("HubMockClock", in: arguments) {
            switch raw.lowercased() {
            case "fixed": options.clock = .fixed(Fixtures.now)
            case "live": options.clock = .live
            default: warnings.append("-HubMockClock \(raw): expected live or fixed")
            }
        }
        if let raw = value("HubMockFail", in: arguments) {
            for rule in raw.split(separator: ",").map({ $0.trimmingCharacters(in: .whitespaces) }) where !rule.isEmpty {
                if let failure = MockFailure(rule: rule) {
                    options.failures.append(failure)
                } else {
                    let known = MockFailure.codes.joined(separator: ", ")
                    warnings.append("-HubMockFail \(rule): unknown code, ignored (known: \(known), or a status 400-599)")
                }
            }
        }
        if let raw = value("HubMockLanguage", in: arguments) {
            options.language = raw
        }
        if let raw = value("HubMockWorkoutSchedule", in: arguments) {
            switch raw.lowercased() {
            case "soon": options.plansWorkout = true
            case "none": options.plansWorkout = false
            default: warnings.append("-HubMockWorkoutSchedule \(raw): expected soon or none")
            }
        }
        return (.mock(options), warnings)
    }

    public var isMock: Bool {
        if case .mock = self { return true }
        return false
    }

    public var isDemo: Bool {
        if case .mock(let options) = self { return options.isDemo }
        return false
    }

    /// The argument right after `-<key>`, looked up by its exact name so a flag without a value
    /// elsewhere on the line cannot shift the pairs. Another `-Key` right after it means no value.
    private static func value(_ key: String, in arguments: [String]) -> String? {
        guard let index = arguments.firstIndex(of: "-\(key)") else { return nil }
        let next = arguments.index(after: index)
        guard next < arguments.endIndex else { return nil }
        let candidate = arguments[next]
        return candidate.first == "-" && candidate.dropFirst().first?.isLetter == true ? nil : candidate
    }

    private static let logger = Logger(subsystem: "lineup", category: "mock")
}
