import Foundation

/// How the remote browser's sites leave the server (`GET`/`PUT /browser/exits`, hub-api.md §31):
/// directly, through a VPN in a country, or through the user's home connection and one of the
/// tailnet's exit nodes, and the rule of each site. A hub without the remote browser, and an
/// older one, answers `404`: the app shows nothing. Read leniently.
public struct BrowserExits: Codable, Hashable, Sendable {
    public var exits: [BrowserExit]
    public var rules: [SiteRule]
    /// The kinds of exit this server has (`vpn`, `home`; `direct` always).
    public var available: [String]
    /// The tailnet's exit nodes; nil when the home connection's control does not answer.
    public var nodes: [ExitNode]?

    public init(exits: [BrowserExit], rules: [SiteRule] = [], available: [String] = [], nodes: [ExitNode]? = nil) {
        self.exits = exits
        self.rules = rules
        self.available = available
        self.nodes = nodes
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        // One exit, rule or node this build cannot read is left out, not the list.
        exits = ((try? container.decodeIfPresent([JSONValue].self, forKey: .exits)) ?? []).compactMap { try? $0.decode(as: BrowserExit.self) }
        rules = ((try? container.decodeIfPresent([JSONValue].self, forKey: .rules)) ?? []).compactMap { try? $0.decode(as: SiteRule.self) }
        available = (try? container.decodeIfPresent([String].self, forKey: .available)) ?? []
        nodes = (try? container.decodeIfPresent([JSONValue].self, forKey: .nodes))?.compactMap { try? $0.decode(as: ExitNode.self) }
    }

    /// The exit of the given kind, if the list has one.
    public func exit(_ kind: BrowserExit.Kind) -> BrowserExit? {
        exits.first { $0.kind == kind }
    }
}

public struct BrowserExit: Codable, Hashable, Sendable, Identifiable {
    public enum Kind: String, LenientEnum {
        case direct
        case vpn
        case home
        case unknown

        public static let unknownValue = Kind.unknown
    }

    public var id: String
    public var kind: Kind
    /// The VPN's country.
    public var country: String?
    /// The home connection's exit node (a node's address).
    public var node: String?
    /// This server has no such exit: the sites that use it are refused, not sent directly.
    public var unavailable: Bool

    public init(kind: Kind, country: String? = nil, node: String? = nil, unavailable: Bool = false) {
        self.id = kind.rawValue
        self.kind = kind
        self.country = country
        self.node = node
        self.unavailable = unavailable
    }

    enum CodingKeys: String, CodingKey { case id, kind, country, node, unavailable }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        kind = try container.decode(Kind.self, forKey: .kind)
        id = (try? container.decodeIfPresent(String.self, forKey: .id)) ?? kind.rawValue
        country = try? container.decodeIfPresent(String.self, forKey: .country)
        node = try? container.decodeIfPresent(String.self, forKey: .node)
        unavailable = (try? container.decodeIfPresent(Bool.self, forKey: .unavailable)) ?? false
    }

    /// What the hub takes: no `unavailable` mark, which it works out itself.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(id, forKey: .id)
        try container.encode(kind, forKey: .kind)
        try container.encodeIfPresent(country, forKey: .country)
        try container.encodeIfPresent(node, forKey: .node)
    }
}

/// Which exit one site takes (a site with no rule goes out directly). The rule covers the
/// site's subdomains.
public struct SiteRule: Codable, Hashable, Sendable, Identifiable {
    public var domain: String
    public var exit: String
    public var unavailable: Bool

    public var id: String { domain }

    public init(domain: String, exit: String, unavailable: Bool = false) {
        self.domain = domain
        self.exit = exit
        self.unavailable = unavailable
    }

    enum CodingKeys: String, CodingKey { case domain, exit, unavailable }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        domain = try container.decode(String.self, forKey: .domain)
        exit = try container.decode(String.self, forKey: .exit)
        unavailable = (try? container.decodeIfPresent(Bool.self, forKey: .unavailable)) ?? false
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(domain, forKey: .domain)
        try container.encode(exit, forKey: .exit)
    }

    /// A site as the user types it: lower case, no dots around it.
    public static func normalized(_ raw: String) -> String {
        raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "."))
    }
}

/// An exit node of the tailnet.
public struct ExitNode: Codable, Hashable, Sendable, Identifiable {
    public enum Kind: String, LenientEnum {
        /// A Linux node that forwards packets.
        case kernel
        /// An Apple TV, a Mac, a phone: it opens the connections again and can trip a bot check.
        case userspace
        case unknown

        public static let unknownValue = Kind.unknown
    }

    public var id: String
    public var name: String
    public var dns: String?
    public var os: String?
    public var online: Bool
    public var selected: Bool
    public var type: Kind

    public init(id: String, name: String, dns: String? = nil, os: String? = nil, online: Bool = true, selected: Bool = false, type: Kind = .unknown) {
        self.id = id
        self.name = name
        self.dns = dns
        self.os = os
        self.online = online
        self.selected = selected
        self.type = type
    }

    enum CodingKeys: String, CodingKey { case id, name, dns, os, online, selected, type }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(String.self, forKey: .id)
        let name = (try? container.decodeIfPresent(String.self, forKey: .name)) ?? ""
        self.name = name.isEmpty ? id : name
        dns = try? container.decodeIfPresent(String.self, forKey: .dns)
        os = try? container.decodeIfPresent(String.self, forKey: .os)
        online = (try? container.decodeIfPresent(Bool.self, forKey: .online)) ?? true
        selected = (try? container.decodeIfPresent(Bool.self, forKey: .selected)) ?? false
        type = (try? container.decodeIfPresent(Kind.self, forKey: .type)) ?? .unknown
    }
}

/// The exits and rules being edited, until the one Save.
public struct BrowserExitsDraft: Equatable, Sendable {
    public var exits: [BrowserExit]
    public var rules: [SiteRule]

    public init(_ source: BrowserExits) {
        exits = source.exits
        rules = source.rules
    }

    public func exit(_ kind: BrowserExit.Kind) -> BrowserExit? {
        exits.first { $0.kind == kind }
    }

    /// Turns the VPN or the home connection on or off; the rules of an exit turned off go with it.
    public mutating func set(_ kind: BrowserExit.Kind, on: Bool) {
        guard kind == .vpn || kind == .home else { return }
        if on {
            guard exit(kind) == nil else { return }
            exits.append(BrowserExit(kind: kind, country: kind == .vpn ? "" : nil, node: kind == .home ? "" : nil))
        } else {
            exits.removeAll { $0.kind == kind }
            rules.removeAll { $0.exit == kind.rawValue }
        }
    }

    public mutating func setCountry(_ country: String) {
        guard let index = exits.firstIndex(where: { $0.kind == .vpn }) else { return }
        exits[index].country = country
    }

    public mutating func setNode(_ node: String) {
        guard let index = exits.firstIndex(where: { $0.kind == .home }) else { return }
        exits[index].node = node
    }

    /// Adds the site's rule, or moves its existing rule to `exit`; false for a blank site or an
    /// exit that is not in the list.
    @discardableResult
    public mutating func addRule(domain: String, exit: String) -> Bool {
        let site = SiteRule.normalized(domain)
        guard !site.isEmpty, exit == "direct" || exits.contains(where: { $0.id == exit }) else { return false }
        rules.removeAll { $0.domain == site }
        rules.append(SiteRule(domain: site, exit: exit))
        return true
    }

    public mutating func setRule(_ domain: String, exit: String) {
        guard let index = rules.firstIndex(where: { $0.domain == domain }) else { return }
        rules[index].exit = exit
    }

    public mutating func removeRule(_ domain: String) {
        rules.removeAll { $0.domain == domain }
    }

    public var update: BrowserExitsUpdate { BrowserExitsUpdate(exits: exits, rules: rules) }
}

/// What `PUT /browser/exits` takes.
public struct BrowserExitsUpdate: Codable, Hashable, Sendable {
    public var exits: [BrowserExit]
    public var rules: [SiteRule]

    public init(exits: [BrowserExit], rules: [SiteRule]) {
        self.exits = exits
        self.rules = rules
    }
}
