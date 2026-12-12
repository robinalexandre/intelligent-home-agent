import Foundation
import HubCore

/// The `hub://` links of DESIGN §3.6, parsed into routes. Notifications, widgets, Live Activities,
/// Spotlight and `-HubRoute` all come through here, and so do the universal links the assistant sends
/// (`https://<LINEUP_LINK_HOST>/lineup/<kind>/<rest>`, `UniversalLink`), read as the `hub://`
/// link of the same path.
///
/// A pairing link is kept apart from the routes on purpose: it changes which server the app
/// trusts, so it is only accepted from the system (a link opened on the device, a scanned or
/// pasted code), always shown with its host and confirmed, and never followed from a link
/// inside the app's own content (see `InAppLinks`) nor from a universal link.
enum DeepLink: Hashable, Sendable {
    case route(Route)
    case pair(PairingLink)

    static let scheme = "hub"
    /// `lineup://` reads like `hub://`. A hub's pairing link uses it
    /// (`lineup://pair?host=<host>&code=<code>`), so it opens this app whatever its bundle id.
    static let schemes: Set<String> = [scheme, "lineup"]

    /// The host this build is associated with (`LINEUP_LINK_HOST`, Info.plist `LineupLinkHost`).
    static let linkHost: String? = {
        guard let host = Bundle.main.object(forInfoDictionaryKey: "LineupLinkHost") as? String,
            !host.isEmpty, !host.contains("$(")
        else { return nil }
        return host
    }()

    /// `pairedHost`: the hub this device is paired with, which a shared link
    /// (`https://<LINEUP_LINK_HOST>/h/<hub host>/…`) must name to open anything.
    init?(_ url: URL, linkHost: String? = DeepLink.linkHost, pairedHost: String? = nil) {
        if url.scheme?.lowercased() == "https" {
            guard let linkHost,
                let link = UniversalLink.hubURL(for: url, host: linkHost)
                    ?? pairedHost.flatMap({ UniversalLink.hubURL(forShared: url, host: linkHost, pairedHost: $0) }),
                case .route(let route)? = DeepLink(link, linkHost: nil)
            else { return nil }
            self = .route(route)
            return
        }
        guard let scheme = url.scheme?.lowercased(), Self.schemes.contains(scheme), let kind = url.host()?.lowercased() else { return nil }
        let segments = url.pathComponents.filter { $0 != "/" }
        let query = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func value(_ name: String) -> String? {
            query.first { $0.name == name }?.value.flatMap { $0.isEmpty ? nil : $0 }
        }
        func id(at index: Int = 0) -> String? {
            guard segments.indices.contains(index) else { return nil }
            let id = segments[index]
            return Self.isPlausibleID(id) ? id : nil
        }

        switch kind {
        case "pair":
            guard let link = PairingLink(host: value("host"), code: value("code"), scheme: value("scheme")) else { return nil }
            self = .pair(link)
            return
        case "today" where segments.isEmpty:
            self = .route(.today(.inbox))
            return
        case "timers" where segments.isEmpty:
            self = .route(.timers(.board))
            return
        case "portrait" where segments.isEmpty:
            self = .route(.settings(.portrait))
            return
        case "dreams" where segments.isEmpty:
            self = .route(.settings(.dreams))
            return
        case "chat" where segments.isEmpty:
            self = .route(.chat(.thread))
            return
        case "fill" where segments.isEmpty:
            // The fill link under a reply asking for a login: a sheet, never a value.
            self = .route(.chat(.fill))
            return
        case "places" where segments.isEmpty:
            self = .route(.settings(.placesHome))
            return
        case "mails" where segments.isEmpty:
            self = .route(.settings(.mailsHome))
            return
        case "watches" where segments.isEmpty:
            self = .route(.watches(.list))
            return
        case "activity" where segments.isEmpty:
            self = .route(.activity)
            return
        case "repos" where segments.isEmpty:
            self = .route(.dev(.repos(nil)))
            return
        case "repos" where segments == ["add"]:
            self = .route(.dev(.repos(.add(provider: value("provider"), signIn: value("sign_in") == "1"))))
            return
        case "repos" where segments.count == 1:
            guard let account = id() else { return nil }
            self = .route(.dev(.repos(.pick(account: account, query: value("q")))))
            return
        case "meals" where segments.count <= 1:
            let day = segments.first.flatMap { LocalDay($0) }
            if segments.first != nil, day == nil { return nil }
            if let capture = value("new").flatMap(MealsRoute.Capture.init(rawValue:)) {
                self = .route(.meals(.new(day: day, capture: capture)))
            } else {
                self = .route(.meals(.day(day)))
            }
            return
        case "workout" where segments.count == 2:
            guard let guide = id(), let session = Int(segments[1]), session >= 0 else { return nil }
            self = .route(.runner(.workout(guideID: guide, session: session)))
            return
        default:
            break
        }

        guard segments.count == 1, let id = id() else { return nil }
        switch kind {
        case "pr": self = .route(.dev(.pullRequest(id: id)))
        case "review": self = .route(.dev(.review(id: id)))
        case "run": self = .route(.dev(.run(id: id)))
        case "deployment": self = .route(.dev(.deployment(id: id)))
        case "issue": self = .route(.dev(.issue(id: id)))
        case "reminder": self = .route(.reminders(.detail(id: id)))
        case "handoff": self = .route(.handoffs(.detail(id: id)))
        case "session":
            let message = value("m").flatMap(Int.init).flatMap { $0 >= 0 ? $0 : nil }
            self = .route(.sessions(.transcript(id: id, message: message)))
        case "guide": self = .route(.guide(id: id))
        case "log": self = .route(.sport(.editLog(id: id)))
        case "note": self = .route(.knowledge(.note(id: id)))
        case "watch": self = .route(.watches(.detail(id: id)))
        case "project": self = .route(.projects(.plan(id: id, space: value("space") == "pro" ? .pro : .perso)))
        default: return nil
        }
    }

    init?(_ text: String, linkHost: String? = DeepLink.linkHost) {
        guard let url = URL(string: text.trimmingCharacters(in: .whitespacesAndNewlines)) else { return nil }
        self.init(url, linkHost: linkHost)
    }

    /// The server's ids: file stems, hashes, `widgets-412-117f2240`.
    static func isPlausibleID(_ id: String) -> Bool {
        !id.isEmpty && id.count <= 200 && !id.contains(where: { $0.isNewline || $0 == "/" || $0 == "\\" })
    }

    /// The link of a route, for "Copier le lien" and the widgets; `nil` for screens that have none.
    static func url(for route: Route) -> URL? {
        var components = URLComponents()
        components.scheme = scheme
        switch route {
        case .today(.inbox): components.host = "today"
        case .chat(.thread): components.host = "chat"
        case .chat(.fill): components.host = "fill"
        case .dev(.pullRequest(let id)): components.host = "pr"; components.path = "/\(id)"
        case .dev(.review(let id)): components.host = "review"; components.path = "/\(id)"
        case .dev(.run(let id)): components.host = "run"; components.path = "/\(id)"
        case .dev(.deployment(let id)): components.host = "deployment"; components.path = "/\(id)"
        case .dev(.issue(let id)): components.host = "issue"; components.path = "/\(id)"
        case .reminders(.detail(let id)): components.host = "reminder"; components.path = "/\(id)"
        case .handoffs(.detail(let id)): components.host = "handoff"; components.path = "/\(id)"
        case .sessions(.transcript(let id, let message)):
            components.host = "session"
            components.path = "/\(id)"
            if let message { components.queryItems = [URLQueryItem(name: "m", value: String(message))] }
        case .guide(let id): components.host = "guide"; components.path = "/\(id)"
        case .sport(.editLog(let id)): components.host = "log"; components.path = "/\(id)"
        case .runner(.workout(let guide, let session)): components.host = "workout"; components.path = "/\(guide)/\(session)"
        case .meals(.day(let day)):
            components.host = "meals"
            if let day { components.path = "/\(day)" }
        case .meals(.new(let day, let capture)):
            components.host = "meals"
            if let day { components.path = "/\(day)" }
            components.queryItems = [URLQueryItem(name: "new", value: capture.rawValue)]
        case .timers(.board): components.host = "timers"
        case .settings(.portrait): components.host = "portrait"
        case .settings(.dreams): components.host = "dreams"
        case .settings(.placesHome): components.host = "places"
        case .settings(.mailsHome): components.host = "mails"
        case .activity: components.host = "activity"
        case .projects(.plan(let id, let space)):
            components.host = "project"
            components.path = "/\(id)"
            components.queryItems = [URLQueryItem(name: "space", value: space.rawValue)]
        case .watches(.list): components.host = "watches"
        case .watches(.detail(let id)): components.host = "watch"; components.path = "/\(id)"
        case .dev(.repos(nil)), .settings(.repos): components.host = "repos"
        case .knowledge(.note(let id)): components.host = "note"; components.path = "/\(id)"
        default: return nil
        }
        return components.url
    }
}

/// `hub://pair?host=<host>&code=<code>`: what the confirmation screen shows before anything is
/// sent. The host is checked again by `HubClient.Configuration` when the pairing starts.
struct PairingLink: Hashable, Sendable {
    var host: String
    var code: String

    /// `scheme=http`: a home server reached without HTTPS. The host keeps it (`http://192.168.1.20`),
    /// and `HubClient.Configuration` refuses it unless the address is one of a home network.
    init?(host: String?, code: String?, scheme: String? = nil) {
        guard let host = host?.trimmingCharacters(in: .whitespacesAndNewlines), !host.isEmpty, host.count <= 253,
            let code = code.map(PairingLink.normalized), PairingLink.isPlausible(code: code)
        else { return nil }
        let scheme = scheme?.lowercased() ?? "https"
        if scheme == "https" {
            self.host = host
        } else if scheme == "http", !host.contains("://") {
            self.host = "http://\(host)"
        } else {
            return nil
        }
        self.code = code
    }

    /// Codes are typed or read aloud: spaces and dashes are dropped, letters upper-cased.
    static func normalized(_ code: String) -> String {
        code.filter { !$0.isWhitespace && $0 != "-" }.uppercased()
    }

    /// Ten characters from the server's alphabet; a little looser, so the server answers a
    /// wrong code with its own words.
    static func isPlausible(code: String) -> Bool {
        (6...32).contains(code.count) && code.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber) }
    }
}
