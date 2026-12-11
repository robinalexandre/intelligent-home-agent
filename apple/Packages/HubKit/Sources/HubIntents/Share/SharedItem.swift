import Foundation
import HubCore
import UniformTypeIdentifiers

/// One thing another app handed to the share sheet (ARCHITECTURE §12): words, a web link, or a
/// file (a picture, a PDF, a document).
public enum SharedItem: Sendable, Hashable {
    case text(String)
    case link(URL)
    case file(name: String, mimetype: String, data: Data)

    /// How a provider is read, from the types it registers.
    public enum Kind: Sendable, Hashable {
        case link, text, file
    }

    /// A file URL is a file whatever else it says; a web address is a link, even when the
    /// provider also offers it as text (Safari); plain text is words; anything else that holds
    /// data is a file. `nil` for a provider that offers nothing readable.
    public static func kind(conformingTo types: [UTType]) -> Kind? {
        if types.contains(where: { $0.conforms(to: .fileURL) }) { return .file }
        if types.contains(where: { $0.conforms(to: .url) }) { return .link }
        if types.contains(where: { $0.conforms(to: .plainText) }) { return .text }
        if types.contains(where: { $0.conforms(to: .image) || $0.conforms(to: .data) || $0.conforms(to: .content) }) { return .file }
        return nil
    }

    /// The MIME type of a file, from its type or its name; the chat's catch-all otherwise.
    public static func mimetype(for type: UTType?, name: String) -> String {
        if let mime = type?.preferredMIMEType { return mime }
        let ext = (name as NSString).pathExtension
        return ext.isEmpty ? "application/octet-stream" : UTType(filenameExtension: ext)?.preferredMIMEType ?? "application/octet-stream"
    }

    /// A short line for the sheet: the words' first line, the link's host, the file's name.
    public var label: String {
        switch self {
        case .text(let text):
            return text.split(whereSeparator: \.isNewline).first.map(String.init) ?? text
        case .link(let url):
            return url.host() ?? url.absoluteString
        case .file(let name, _, _):
            return name
        }
    }

    public var isFile: Bool {
        if case .file = self { return true }
        return false
    }

    public var isImage: Bool {
        if case .file(_, let mimetype, _) = self { return mimetype.lowercased().hasPrefix("image/") }
        return false
    }

    public var isAudio: Bool {
        if case .file(_, let mimetype, _) = self { return mimetype.lowercased().hasPrefix("audio/") }
        return false
    }
}

/// What leaves for the chat: the person's words first, then each link and each shared text on
/// its own line, and the files as uploads. Built as the composer builds a message, under the
/// same limits (`ChatUpload`, `ChatMessageIn.textLimit`, hub-api.md §20.3).
public struct ShareDraft: Sendable, Hashable {
    public var items: [SharedItem]
    public var message: String

    public init(items: [SharedItem], message: String = "") {
        self.items = items
        self.message = message
    }

    /// Why a draft cannot go, found before anything is sent.
    public enum Refusal: Error, Sendable, Hashable {
        case nothingToSend
        case tooManyFiles(limit: Int)
        case fileTooLarge(name: String, limitBytes: Int)
        case tooLargeTogether(limitBytes: Int)
        /// The hub takes a voice message alone: an audio file shares with nothing else.
        case voiceGoesAlone
    }

    public var files: [ChatUpload] {
        items.compactMap { item in
            guard case .file(let name, let mimetype, let data) = item else { return nil }
            return ChatUpload(name: name, mimetype: mimetype, data: data)
        }
    }

    /// The message's text: the words typed, then the links, then the shared texts, each on its
    /// own line, cut at the chat's limit (the links come before anything that may be cut).
    public var text: String {
        var lines: [String] = []
        let typed = message.trimmingCharacters(in: .whitespacesAndNewlines)
        if !typed.isEmpty { lines.append(typed) }
        for item in items {
            if case .link(let url) = item { lines.append(url.absoluteString) }
        }
        for item in items {
            if case .text(let words) = item {
                let trimmed = words.trimmingCharacters(in: .whitespacesAndNewlines)
                if !trimmed.isEmpty { lines.append(trimmed) }
            }
        }
        let joined = lines.joined(separator: "\n")
        guard joined.count > ChatMessageIn.textLimit else { return joined }
        return String(joined.prefix(ChatMessageIn.textLimit - 1)) + "…"
    }

    public func check() throws(Refusal) {
        let files = files
        let text = text
        guard !text.isEmpty || !files.isEmpty else { throw Refusal.nothingToSend }
        guard files.count <= ChatUpload.maxCount else { throw Refusal.tooManyFiles(limit: ChatUpload.maxCount) }
        if let big = files.first(where: { $0.data.count > ChatUpload.maxBytes }) {
            throw Refusal.fileTooLarge(name: big.name, limitBytes: ChatUpload.maxBytes)
        }
        guard files.reduce(0, { $0 + $1.data.count }) <= ChatUpload.maxTotalBytes else {
            throw Refusal.tooLargeTogether(limitBytes: ChatUpload.maxTotalBytes)
        }
        if items.contains(where: \.isAudio), items.count > 1 || !text.isEmpty { throw Refusal.voiceGoesAlone }
    }

    /// The message as `POST /chat/messages` takes it, or why it cannot go.
    public func chatMessage() throws(Refusal) -> ChatMessageIn {
        try check()
        return ChatMessageIn(text: text, files: files)
    }
}
