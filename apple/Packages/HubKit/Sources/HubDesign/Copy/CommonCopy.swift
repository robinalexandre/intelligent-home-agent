import Foundation
import HubCore
import SwiftUI

extension Bundle {
    /// The bundle that holds the asset catalog and the `Common` string table.
    public static var hubDesign: Bundle { .module }
}

/// The shared words of `Common.xcstrings` (ARCHITECTURE §10). Features keep their own tables.
public enum CommonCopy {
    public static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Common", bundle: Bundle.module.inAppLanguage, locale: .hub)
    }

    public static var cancel: String { string("common.cancel") }
    public static var save: String { string("common.save") }
    public static var retry: String { string("common.retry") }
    public static var close: String { string("common.close") }
    public static var done: String { string("common.done") }
    public static var edit: String { string("common.edit") }
    public static var delete: String { string("common.delete") }
    public static var restore: String { string("common.restore") }
    public static var open: String { string("common.open") }
    public static var more: String { string("common.more") }
    public static var jumpToLatest: String { string("common.jump_to_latest") }
    public static var copy: String { string("common.copy") }
    public static var copied: String { string("common.copied") }
    public static var undo: String { string("common.undo") }
    public static var discardTitle: String { string("common.discard.title") }
    public static var discardConfirm: String { string("common.discard.confirm") }
    public static var discardKeep: String { string("common.discard.keep") }
    public static var nothingSelected: String { string("common.nothing_selected") }
    public static var preparing: String { string("common.preparing") }
    public static var refreshedWorkLater: String { string("common.refreshed") }

    public static func seeAll(_ count: Int) -> String { string("common.see_all \(count)") }

    /// "En attente d'envoi": a write queued in the outbox.
    public static var pendingSend: String { string("status.pending_send") }
    /// "Échec de l'envoi".
    public static var sendFailed: String { string("state.send_failed") }
    /// "Indisponible hors ligne", on an action that needs the server.
    public static var unavailableOffline: String { string("state.unavailable_offline") }
    /// "Hors ligne.", the short banner when there is no cache time to give.
    public static var offlineShort: String { string("banner.offline.short") }
    public static var imageLoading: String { string("image.loading") }
    public static var imageUnavailable: String { string("image.unavailable") }
    /// The spoken hint of a wiki link to a fiche that does not exist.
    public static var missingNote: String { string("markdown.missing_note") }

    /// "non lu" or "non lue", agreeing with the item's noun ("une PR", "un rappel").
    public static func unread(_ gender: GrammaticalGender = .masculine) -> String {
        gender == .feminine ? string("status.unread.feminine") : string("status.unread")
    }
}

/// The gender of the noun a shared adjective agrees with.
public enum GrammaticalGender: Sendable {
    case masculine
    case feminine
}

extension Locale {
    /// Dates, numbers and plurals in the app's language, with the person's region (DESIGN §14).
    public static var hub: Locale { HubLanguage.locale }
}

extension Text {
    /// A word of the shared `Common` table.
    public init(common key: LocalizedStringKey) {
        self.init(key, tableName: "Common", bundle: Bundle.module.inAppLanguage)
    }
}
