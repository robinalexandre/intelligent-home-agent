import Foundation
import HubCore
import HubIntents

/// The sheet's words (`Share.xcstrings`, this extension's bundle).
enum ShareCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Share", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    static func outcome(_ outcome: ShareSend.Outcome) -> String {
        switch outcome {
        case .notPaired: string("share.unpaired")
        case .chatOff: string("share.chat.off")
        case .failed(let words): words
        case .sent: ""
        }
    }

    static func refusal(_ refusal: ShareDraft.Refusal) -> String {
        switch refusal {
        case .nothingToSend: ""
        case .tooManyFiles(let limit): string("share.refusal.too_many \(limit)")
        case .fileTooLarge(let name, let bytes): string("share.refusal.file_too_large \(name) \(bytes / (1024 * 1024))")
        case .tooLargeTogether(let bytes): string("share.refusal.together \(bytes / (1024 * 1024))")
        case .voiceGoesAlone: string("share.refusal.voice_alone")
        }
    }

    /// The SF Symbol of an item's row, as the chat draws its files.
    static func symbol(for item: SharedItem) -> String {
        switch item {
        case .link: return "link"
        case .text: return "text.quote"
        case .file(_, let mimetype, _):
            switch mimetype.lowercased() {
            case let type where type.hasPrefix("image/"): return "photo"
            case let type where type.hasPrefix("audio/"): return "waveform"
            case "application/pdf": return "doc.richtext"
            case let type where type.hasPrefix("text/"): return "doc.text"
            case let type where type.contains("sheet") || type.contains("excel"): return "tablecells"
            case let type where type.contains("presentation"): return "rectangle.on.rectangle"
            default: return "doc"
            }
        }
    }
}
