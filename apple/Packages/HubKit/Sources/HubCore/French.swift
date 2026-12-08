import Foundation

/// French elision before a name, for copy that puts the assistant's name (set on the hub) after
/// « que », « de », « le » or « la ». The web app's `before` in `shared/assistant.ts` says the same.
public enum French {
    public enum Word: String, Sendable {
        case que, de, le, la
    }

    /// « qu’Alma », « que Sam », « d’Élise », « l’Hugo »: elided before a vowel, accented or
    /// not, and before an h, taken as mute.
    public static func before(_ word: Word, _ name: String) -> String {
        guard elides(name) else { return "\(word.rawValue) \(name)" }
        return "\(word.rawValue.dropLast())’\(name)"
    }

    static func elides(_ word: String) -> Bool {
        guard let first = word.trimmingCharacters(in: .whitespaces).first else { return false }
        let letter = String(first).folding(options: [.diacriticInsensitive, .caseInsensitive], locale: nil)
        return ["a", "e", "i", "o", "u", "y", "h"].contains(letter) || "œæŒÆ".contains(first)
    }
}
