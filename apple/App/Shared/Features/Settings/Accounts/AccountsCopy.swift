import Foundation
import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// The Accounts screen's words (`Accounts.xcstrings`).
enum AccountsCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Accounts", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    static func service(_ service: AccountService) -> String {
        switch service {
        case .mail: string("accounts.service.mail")
        case .calendar: string("accounts.service.calendar")
        case .contacts: string("accounts.service.contacts")
        case .unknown: ""
        }
    }

    /// "Mails · Agendas", the services an account runs; "En pause" when none does.
    static func summary(_ account: Account) -> String {
        if account.paused { return string("accounts.status.paused") }
        let running = account.offered.filter(account.runs).map(service)
        return running.isEmpty ? string("accounts.summary.none") : running.joined(separator: " · ")
    }

    static func status(_ account: Account) -> String? {
        switch account.status {
        case .needsSignIn: string("accounts.status.needs_sign_in")
        case .error: account.error ?? string("accounts.status.error")
        case .paused, .ok, .unknown: nil
        }
    }

    /// What the hub refused, said for the user; `nil` for an error the shared row explains.
    static func message(_ error: APIError) -> String? {
        switch error {
        case .notFound, .disabled: string("accounts.error.off")
        case .server(422, "sign_in_failed"?, _): string("accounts.error.sign_in_failed")
        case .server(409, "exists"?, _): string("accounts.error.exists")
        case .server(409, "not_available"?, _): string("accounts.error.not_available")
        case .server(409, "reauthorize"?, _): string("accounts.error.reauthorize")
        case .upstream: string("accounts.error.upstream")
        case .invalid: string("accounts.error.invalid")
        default: nil
        }
    }

    static func flowEnded(_ status: SignInFlowStatus) -> String {
        switch status {
        case .expired: string("accounts.code.expired")
        case .declined: string("accounts.code.declined")
        default: string("accounts.code.failed")
        }
    }
}

extension AccountProviderID {
    var symbol: String {
        switch self {
        case .icloud: "icloud.fill"
        case .google: "g.circle.fill"
        case .microsoft: "m.circle.fill"
        case .fastmail: "f.circle.fill"
        case .hostinger: "h.circle.fill"
        case .ovh: "o.circle.fill"
        case .other, .unknown: "server.rack"
        }
    }

    var tint: Color {
        switch self {
        case .icloud: .blue
        case .google: .red
        case .microsoft: .indigo
        case .fastmail: .orange
        case .hostinger: .purple
        case .ovh: .teal
        case .other, .unknown: .gray
        }
    }
}

/// The provider's tile, as Réglages' rows have theirs.
struct AccountProviderIcon: View {
    let provider: AccountProviderID
    var side: CGFloat = 29

    var body: some View {
        SettingsIcon(symbol: provider.symbol, color: provider.tint, side: side)
    }
}

/// A notice for what the hub refused, or the shared error row with its retry.
struct AccountsErrorRow: View {
    let error: APIError
    let retry: @MainActor () -> Void

    var body: some View {
        if let text = AccountsCopy.message(error) {
            SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusPending, text: text)
        } else {
            SettingsErrorRow(error: error, retry: retry)
        }
    }
}
