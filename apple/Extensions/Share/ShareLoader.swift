import Foundation
import HubIntents
import UniformTypeIdentifiers

/// Reads what the system handed the sheet: each attachment of each input item as a link, words
/// or a file (`SharedItem.kind`), pictures fitted to what the chat takes (`ShareImage`). Every
/// value crosses from the provider's callback as a String, a URL or Data, nothing else.
@MainActor
enum ShareLoader {
    static func items(in inputs: [Any]) async -> [SharedItem] {
        var items: [SharedItem] = []
        for case let input as NSExtensionItem in inputs {
            for provider in input.attachments ?? [] {
                if let item = await load(provider) { items.append(item) }
            }
            if items.isEmpty, let words = input.attributedContentText?.string.trimmingCharacters(in: .whitespacesAndNewlines),
                !words.isEmpty
            {
                items.append(.text(words))
            }
        }
        return items
    }

    static func load(_ provider: NSItemProvider) async -> SharedItem? {
        let types = provider.registeredTypeIdentifiers.compactMap { UTType($0) }
        switch SharedItem.kind(conformingTo: types) {
        case .link?:
            if let item = await link(provider) { return item }
            return await text(provider)
        case .text?: return await text(provider)
        case .file?: return await file(provider, types: types)
        case nil: return nil
        }
    }

    private static func link(_ provider: NSItemProvider) async -> SharedItem? {
        let url: URL? = await withCheckedContinuation { continuation in
            provider.loadItem(forTypeIdentifier: UTType.url.identifier, options: nil) { @Sendable loaded, _ in
                if let url = loaded as? NSURL {
                    continuation.resume(returning: url as URL)
                } else if let data = loaded as? NSData {
                    continuation.resume(returning: URL(dataRepresentation: Data(referencing: data), relativeTo: nil))
                } else {
                    continuation.resume(returning: nil)
                }
            }
        }
        guard let url, !url.isFileURL else { return nil }
        return .link(url)
    }

    private static func text(_ provider: NSItemProvider) async -> SharedItem? {
        let words: String? = await withCheckedContinuation { continuation in
            provider.loadItem(forTypeIdentifier: UTType.plainText.identifier, options: nil) { @Sendable loaded, _ in
                if let text = loaded as? NSString {
                    continuation.resume(returning: text as String)
                } else if let data = loaded as? NSData {
                    continuation.resume(returning: String(decoding: Data(referencing: data), as: UTF8.self))
                } else {
                    continuation.resume(returning: nil)
                }
            }
        }
        guard let words = words?.trimmingCharacters(in: .whitespacesAndNewlines), !words.isEmpty else { return nil }
        return .text(words)
    }

    /// The file under its own type when the provider has one (a picture, a PDF), else through
    /// the file URL it points at. A picture is re-encoded when the chat would not read it.
    private static func file(_ provider: NSItemProvider, types: [UTType]) async -> SharedItem? {
        let own = types.first(where: { $0.conforms(to: .image) })
            ?? types.first(where: { !$0.conforms(to: .url) && !$0.isDynamic })
        var loaded: (name: String, data: Data)?
        if let own {
            loaded = await representation(of: provider, as: own)
        }
        if loaded == nil, types.contains(where: { $0.conforms(to: .fileURL) }) {
            loaded = await pointedFile(provider)
        }
        guard let loaded else { return nil }
        let type = own ?? UTType(filenameExtension: (loaded.name as NSString).pathExtension)
        let name = Self.name(provider.suggestedName, or: loaded.name, type: type)
        let item = SharedItem.file(name: name, mimetype: SharedItem.mimetype(for: type, name: name), data: loaded.data)
        return ShareImage.fitted(item) ?? item
    }

    private static func representation(of provider: NSItemProvider, as type: UTType) async -> (name: String, data: Data)? {
        await withCheckedContinuation { continuation in
            _ = provider.loadFileRepresentation(forTypeIdentifier: type.identifier) { @Sendable url, _ in
                guard let url, let data = try? Data(contentsOf: url) else {
                    continuation.resume(returning: nil)
                    return
                }
                continuation.resume(returning: (url.lastPathComponent, data))
            }
        }
    }

    private static func pointedFile(_ provider: NSItemProvider) async -> (name: String, data: Data)? {
        await withCheckedContinuation { continuation in
            provider.loadItem(forTypeIdentifier: UTType.fileURL.identifier, options: nil) { @Sendable loaded, _ in
                let pointed = (loaded as? NSURL).map { $0 as URL }
                    ?? (loaded as? NSData).flatMap { URL(dataRepresentation: Data(referencing: $0), relativeTo: nil) }
                guard let url = pointed, url.isFileURL
                else {
                    continuation.resume(returning: nil)
                    return
                }
                let scoped = url.startAccessingSecurityScopedResource()
                defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                guard let data = try? Data(contentsOf: url) else {
                    continuation.resume(returning: nil)
                    return
                }
                continuation.resume(returning: (url.lastPathComponent, data))
            }
        }
    }

    /// The name the sender suggests (Photos: "IMG_0042", no extension), given the type's
    /// extension when it has none; else the file's own name.
    static func name(_ suggested: String?, or fileName: String, type: UTType?) -> String {
        let suggested = suggested?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        guard !suggested.isEmpty else { return fileName }
        if !(suggested as NSString).pathExtension.isEmpty { return suggested }
        if let ext = type?.preferredFilenameExtension { return suggested + "." + ext }
        let fileExt = (fileName as NSString).pathExtension
        return fileExt.isEmpty ? suggested : suggested + "." + fileExt
    }
}
