import Foundation
import HubAPI
import HubCore
import HubDesign

/// The words of the remote browser and of the fill sheet (`Browser.xcstrings`).
enum BrowserCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Browser", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    /// Why a fill did not happen, plainly; `vault` names the vault asked, when one was.
    @MainActor
    static func message(for error: APIError, vault: String? = nil) -> String {
        let name = PasswordVault.name(vault ?? "")
        switch error.fillRefusal {
        case .originChanged: return string("browser.fill.origin_changed")
        case .inFrame: return string("browser.fill.in_frame")
        case .noField: return string("browser.fill.no_field")
        case .noLogin: return string("browser.fill.no_login \(name)")
        case .severalLogins: return string("browser.fill.several_logins \(name)")
        case .insecure: return string("browser.fill.insecure")
        case .untrustedPairing: return string("browser.fill.untrusted_pairing")
        case .passkeyRequired, .noPasskey: return string("browser.fill.passkey")
        case nil: break
        }
        if case .notFound = error { return string("browser.fill.not_running") }
        return FeatureConfigureSheet.message(for: error)
    }
}
