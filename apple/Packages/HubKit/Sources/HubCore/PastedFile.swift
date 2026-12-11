import Foundation
import UniformTypeIdentifiers

/// Which of the clipboard's contents becomes a file of the message, from the type identifiers
/// its source wrote. What is text stays text: a spreadsheet's cells or a word processor's
/// paragraph also carry a picture of themselves.
public enum PastedFile {
    private static let plainTexts: Set<UTType> = [.plainText, .utf8PlainText, .utf16PlainText]
    private static let inlineKinds: [UTType] = [.text, .url, .rtfd, .flatRTFD, .webArchive, .internetLocation]

    /// The type to read as a file, or `nil` when the paste is text. `name` is the file's own
    /// name, when its source gave one; `text` the plain text beside it, when it is known: a
    /// browser adds a copied image's address, which is no reason to paste the address.
    public static func type(of identifiers: [String], name: String? = nil, text: String? = nil) -> UTType? {
        let types = identifiers.compactMap { UTType($0) }.filter { !$0.isDynamic && $0.preferredFilenameExtension != nil }
        let isNamed = name.map { !($0 as NSString).pathExtension.isEmpty } ?? false
        let hasText = identifiers.contains { UTType($0).map(plainTexts.contains) ?? false }
        if hasText, !isNamed, !(text.map(isAddress) ?? false) { return nil }
        return types.first { $0.conforms(to: .image) }
            ?? types.first { type in type.conforms(to: .data) && !inlineKinds.contains { type.conforms(to: $0) } }
            ?? (isNamed ? types.first { $0.conforms(to: .text) } : nil)
    }

    /// The file's name: its own, with the extension its type calls for when it lacks one.
    public static func name(_ suggested: String?, type: UTType) -> String {
        let base = suggested.flatMap { $0.isEmpty ? nil : $0 } ?? "document"
        guard (base as NSString).pathExtension.isEmpty, let ext = type.preferredFilenameExtension else { return base }
        return "\(base).\(ext)"
    }

    private static func isAddress(_ text: String) -> Bool {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.contains(where: \.isWhitespace), let scheme = URL(string: trimmed)?.scheme?.lowercased() else {
            return false
        }
        return ["http", "https", "file", "data", "blob"].contains(scheme)
    }
}
