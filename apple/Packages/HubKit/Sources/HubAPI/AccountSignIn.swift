import CryptoKit
import Foundation
import HubCore

/// Proof Key for Code Exchange (RFC 7636), S256: the verifier stays in this app until it goes to
/// the hub with the code, so a code caught on the way is useless to anyone else.
public struct PKCE: Sendable, Hashable {
    public let verifier: String
    public let challenge: String

    /// 32 random bytes, base64url: 43 characters of the unreserved set.
    public static func make() -> PKCE {
        var generator = SystemRandomNumberGenerator()
        let bytes = (0..<32).map { _ in UInt8.random(in: .min ... .max, using: &generator) }
        return PKCE(verifier: base64URL(Data(bytes)))
    }

    public init(verifier: String) {
        self.verifier = verifier
        self.challenge = Self.challenge(for: verifier)
    }

    public static func challenge(for verifier: String) -> String {
        base64URL(Data(SHA256.hash(data: Data(verifier.utf8))))
    }

    public static func base64URL(_ data: Data) -> String {
        data.base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    /// A random `state`, checked when the provider sends the browser back.
    public static func state() -> String { make().verifier }
}

/// Google's sign-in as the Apple app opens it (hub-api.md §28): the hub's iOS client id, PKCE,
/// offline access, and the scopes of the services ticked.
public enum GoogleSignIn {
    public static func scopes(_ app: AccountOAuthApp, for choices: AccountChoices) -> String {
        var parts = (app.scopes["base"] ?? "openid email").split(separator: " ").map(String.init)
        if choices.mail?.on == true, let mail = app.scopes["mail"] { parts += mail.split(separator: " ").map(String.init) }
        if choices.calendar?.on == true {
            let key = choices.calendar?.access == .write ? "calendar_write" : "calendar_read"
            if let calendar = app.scopes[key] { parts += calendar.split(separator: " ").map(String.init) }
        }
        var seen = Set<String>()
        return parts.filter { seen.insert($0).inserted }.joined(separator: " ")
    }

    public static func authorizeURL(_ app: AccountOAuthApp, choices: AccountChoices, pkce: PKCE, state: String, hint: String? = nil) -> URL? {
        guard let base = app.authorizeURL, var components = URLComponents(url: base, resolvingAgainstBaseURL: false) else { return nil }
        var items = components.queryItems ?? []
        items += [
            URLQueryItem(name: "client_id", value: app.clientID),
            URLQueryItem(name: "redirect_uri", value: app.redirectURI),
            URLQueryItem(name: "response_type", value: "code"),
            URLQueryItem(name: "scope", value: scopes(app, for: choices)),
            URLQueryItem(name: "code_challenge", value: pkce.challenge),
            URLQueryItem(name: "code_challenge_method", value: "S256"),
            URLQueryItem(name: "access_type", value: "offline"),
            URLQueryItem(name: "prompt", value: "consent"),
            URLQueryItem(name: "include_granted_scopes", value: "true"),
            URLQueryItem(name: "state", value: state),
        ]
        if let hint, !hint.isEmpty { items.append(URLQueryItem(name: "login_hint", value: hint)) }
        components.queryItems = items
        return components.url
    }

    public enum CallbackError: Error, Equatable, Sendable {
        /// The user said no on Google's page (`error=access_denied`), or another error code.
        case refused(String)
        /// Not the sign-in this app started.
        case wrongState
        case noCode
    }

    /// The code from the URL Google sent the browser back to.
    public static func code(from callback: URL, state: String) throws(CallbackError) -> String {
        let items = URLComponents(url: callback, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func value(_ name: String) -> String? { items.first { $0.name == name }?.value }
        if let error = value("error") { throw .refused(error) }
        guard value("state") == state else { throw .wrongState }
        guard let code = value("code"), !code.isEmpty else { throw .noCode }
        return code
    }
}
