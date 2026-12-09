import Foundation
import HubAPI
import HubCore
import HubDesign

/// The words of the followed repositories (`dev.repos.*` in `Dev.xcstrings`). Provider labels,
/// hosts, logins and paths come from the hub and are shown as they are.
enum ReposCopy {
    static func string(_ key: String.LocalizationValue) -> String { DevCopy.string(key) }

    static func symbol(_ provider: DevProviderKind) -> String {
        switch provider {
        case .github: "chevron.left.forwardslash.chevron.right"
        case .gitlab: "shippingbox"
        case .ado: "building.2"
        case .unknown: "questionmark.folder"
        }
    }

    static func symbol(_ host: DevHost) -> String {
        switch host {
        case .github: symbol(DevProviderKind.github)
        case .gitlab: symbol(DevProviderKind.gitlab)
        case .ado: symbol(DevProviderKind.ado)
        case .unknown: "folder"
        }
    }

    static func kind(_ kind: FollowKind) -> String {
        switch kind {
        case .prs: string("dev.repos.kind.prs")
        case .ci: string("dev.repos.kind.ci")
        case .issues: string("dev.repos.kind.issues")
        case .security: string("dev.repos.kind.security")
        case .jobs: string("dev.repos.kind.jobs")
        case .unknown: ""
        }
    }

    static func kindDetail(_ kind: FollowKind) -> String {
        switch kind {
        case .prs: string("dev.repos.kind.prs.detail")
        case .ci: string("dev.repos.kind.ci.detail")
        case .issues: string("dev.repos.kind.issues.detail")
        case .security: string("dev.repos.kind.security.detail")
        case .jobs: string("dev.repos.kind.jobs.detail")
        case .unknown: ""
        }
    }

    static func kindSymbol(_ kind: FollowKind) -> String {
        switch kind {
        case .prs: "arrow.triangle.pull"
        case .ci: "bolt.horizontal"
        case .issues: "smallcircle.filled.circle"
        case .security: "shield.lefthalf.filled"
        case .jobs: "hammer"
        case .unknown: "circle"
        }
    }

    /// "Pull requests · CI runs", or "Nothing followed".
    static func follows(_ follow: RepoFollow, among kinds: [FollowKind]) -> String {
        let on = follow.on(among: kinds)
        guard !on.isEmpty else { return string("dev.repos.repo.nothing") }
        return on.map(kind).joined(separator: " · ")
    }

    /// "Signed in as sam", "With a token", "Through your computers".
    static func auth(_ account: DevAccount) -> String {
        switch account.auth {
        case .device:
            account.login.map { string("dev.repos.auth.device \($0)") } ?? string("dev.repos.auth.device_nologin")
        case .token:
            account.login.map { string("dev.repos.auth.token \($0)") } ?? string("dev.repos.auth.token_nologin")
        case .computers: string("dev.repos.auth.computers")
        case .server: string("dev.repos.auth.server")
        case .unknown: account.login ?? ""
        }
    }

    /// "github.com", "acme · dev.azure.com".
    static func place(_ account: DevAccount) -> String {
        [account.org, account.host].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")
    }

    /// What a failed call means here, said for this screen; `nil` for the general words.
    static func message(for error: APIError, host: String) -> String? {
        switch error {
        case .server(409, "exists"?, _): string("dev.repos.error.exists")
        case .server(409, "no_oauth_app"?, _): string("dev.repos.error.no_oauth_app \(host)")
        case .server(409, "no_device_flow"?, _): string("dev.repos.error.no_device_flow")
        case .server(409, "signed_out"?, _): string("dev.repos.error.signed_out")
        case .server(409, "token_refused"?, _): string("dev.repos.error.token_refused")
        case .server(409, "too_many"?, _): string("dev.repos.error.too_many")
        case .invalid("host"?, _), .invalid("local_network"?, _), .invalid("port"?, _): fieldProblem(error, host: host)?.text
        case .invalid("token"?, _): string("dev.repos.error.token \(host)")
        case .invalid: string("dev.repos.error.invalid")
        case .hostUnreachable: string("dev.repos.error.host_unreachable")
        case .upstream: string("dev.repos.error.upstream \(host)")
        default: nil
        }
    }

    /// A refusal about the host, its local network or its port: which field, and the server's own
    /// sentence (it names the setting to change), else ours.
    static func fieldProblem(_ error: APIError, host: String) -> (field: String, text: String)? {
        let fallbacks = [
            "host": string("dev.repos.error.host_not_allowed \(host)"),
            "local_network": string("dev.repos.error.local_network \(host)"),
            "port": string("dev.repos.add.port.invalid"),
        ]
        for (field, fallback) in fallbacks {
            guard let detail = error.problem(on: field) else { continue }
            let trimmed = detail.trimmingCharacters(in: .whitespacesAndNewlines)
            return (field, trimmed.isEmpty ? fallback : trimmed)
        }
        return nil
    }

    /// The message of any failure: this screen's words, else the app's.
    static func anyMessage(for error: APIError, host: String) -> String {
        message(for: error, host: host) ?? ErrorCopy.message(for: error.settingsErrorCase())
    }

    /// Where to make a token: the provider's page, the organization put in for Azure DevOps;
    /// https only.
    static func tokenPage(_ provider: DevProvider, org: String?) -> URL? {
        guard var text = provider.tokenURL, !text.isEmpty else { return nil }
        if text.contains("{org}") {
            let org = org?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            guard !org.isEmpty, let encoded = org.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) else { return nil }
            text = text.replacing("{org}", with: encoded)
        }
        guard let url = URL(string: text), url.scheme?.lowercased() == "https" else { return nil }
        return url
    }
}
