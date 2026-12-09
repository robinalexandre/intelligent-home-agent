import Foundation
import HubCore

/// A connector's browser sign-in as the Apple app runs it (hub-api.md §2.10): where the service
/// sends the browser back, and what came back. The PKCE verifier stays on the server; the app
/// only checks the state it saw in the login page's address before handing anything over.
public enum ConnectorSignIn {
    public static let callbackPath = "/connectors/callback"

    /// Where the service sends the browser back, caught by `ASWebAuthenticationSession` before
    /// anything loads: `https://<shared link host>/h/<hub host>/connectors/callback`. Only a
    /// shared link host lists this app under `webcredentials`, which an `https` callback needs; a
    /// build associated with its hub's own domain gets `nil` (the sign-in is made from the web
    /// app there, or with `scripts/mcp_login.py`).
    public static func redirectURI(linkHost: String?, pairedHost: String) -> URL? {
        guard let hub = hostname(pairedHost) else { return nil }
        let link = linkHost?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? ""
        guard !link.isEmpty, link != hub.host, !hub.host.hasSuffix(".\(link)") else { return nil }
        return URL(string: "https://\(link)\(UniversalLink.sharedPrefix)/\(hub.host)\(callbackPath)")
    }

    /// The `state` the server put in the login page's address.
    public static func state(of authorizeURL: URL) -> String? {
        let items = URLComponents(url: authorizeURL, resolvingAgainstBaseURL: false)?.queryItems ?? []
        guard let state = items.first(where: { $0.name == "state" })?.value, !state.isEmpty else { return nil }
        return state
    }

    public enum CallbackError: Error, Equatable, Sendable {
        /// Not the address this sign-in waits on.
        case wrongAddress
        /// Not the sign-in this app started: nothing is handed to the server.
        case wrongState
        case noCode
    }

    /// What the server needs from the address the browser came back to: the code (or the
    /// service's error) with the state, once the state and the address are this sign-in's.
    public static func completion(from callback: URL, redirectURI: URL, state: String) throws(CallbackError) -> ConnectorSignInCompletion {
        guard callback.scheme?.lowercased() == "https", callback.host()?.lowercased() == redirectURI.host()?.lowercased(),
            callback.path() == redirectURI.path()
        else { throw .wrongAddress }
        let items = URLComponents(url: callback, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func value(_ name: String) -> String? { items.first { $0.name == name }?.value }
        guard let returned = value("state"), returned == state else { throw .wrongState }
        if let error = value("error"), !error.isEmpty { return ConnectorSignInCompletion(state: state, error: error) }
        guard let code = value("code"), !code.isEmpty else { throw .noCode }
        return ConnectorSignInCompletion(state: state, code: code)
    }

    /// A pairing's host (`hub.example.com`, `hub.example.com:8443`, or an address with a scheme):
    /// its name, and its name with the port.
    static func hostname(_ pairing: String) -> (host: String, authority: String)? {
        let text = pairing.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: text.contains("://") ? text : "https://\(text)"),
            let host = url.host()?.lowercased(), !host.isEmpty
        else { return nil }
        return (host, url.port.map { "\(host):\($0)" } ?? host)
    }

    /// The short name a label suggests: lowercase letters, digits and `_`, a letter first.
    public static func suggestedName(for label: String) -> String {
        let folded = label.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: nil).lowercased()
        var name = ""
        for character in folded {
            if character.isASCII && (character.isLetter || character.isNumber) {
                name.append(character)
            } else if !name.isEmpty, name.last != "_" {
                name.append("_")
            }
        }
        while name.last == "_" { name.removeLast() }
        while let first = name.first, !first.isLetter { name.removeFirst() }
        return String(name.prefix(20))
    }

    /// The server's own rule for a short name.
    public static func isValidName(_ name: String) -> Bool {
        name.wholeMatch(of: /[a-z][a-z0-9_]{0,19}/) != nil
    }
}
