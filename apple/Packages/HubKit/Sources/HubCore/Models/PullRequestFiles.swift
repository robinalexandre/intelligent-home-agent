import Foundation

/// How a pull request changed a file, in GitHub's words. A word added later reads as `.unknown`.
public enum FileChangeStatus: String, LenientEnum, CaseIterable {
    case added, removed, modified, renamed, copied, changed, unchanged, unknown

    public static let unknownValue = FileChangeStatus.unknown
}

/// One hunk of a file's diff: its header's ranges and its lines, each still carrying its mark
/// (space, `+`, `-`, or `\` for a note). The line numbers are counted here, from the header.
public struct DiffHunk: Codable, Hashable, Sendable, Identifiable {
    /// The hunk's place in its file, as `POST /sessions/remote/draft` names it.
    public var index: Int
    public var oldStart: Int
    public var oldLines: Int
    public var newStart: Int
    public var newLines: Int
    /// The text after the header's second `@@`, often the enclosing function.
    public var section: String?
    public var lines: [String]

    public var id: Int { index }

    public init(
        index: Int, oldStart: Int, oldLines: Int, newStart: Int, newLines: Int, section: String? = nil, lines: [String] = []
    ) {
        self.index = index
        self.oldStart = oldStart
        self.oldLines = oldLines
        self.newStart = newStart
        self.newLines = newLines
        self.section = section
        self.lines = lines
    }

    enum CodingKeys: String, CodingKey {
        case index, section, lines
        case oldStart = "old_start"
        case oldLines = "old_lines"
        case newStart = "new_start"
        case newLines = "new_lines"
    }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        index = try values.decode(Int.self, forKey: .index)
        oldStart = (try? values.decodeIfPresent(Int.self, forKey: .oldStart)) ?? 0
        oldLines = (try? values.decodeIfPresent(Int.self, forKey: .oldLines)) ?? 0
        newStart = (try? values.decodeIfPresent(Int.self, forKey: .newStart)) ?? 0
        newLines = (try? values.decodeIfPresent(Int.self, forKey: .newLines)) ?? 0
        section = (try? values.decodeIfPresent(String.self, forKey: .section))?.flatMap { $0.isEmpty ? nil : $0 }
        lines = (try? values.list([String].self, .lines)) ?? []
    }

    /// The lines it covers, on the new side, or on the old side when it only removes.
    public var lineRange: ClosedRange<Int>? {
        if newLines > 0 { return newStart...(newStart + newLines - 1) }
        if oldLines > 0 { return oldStart...(oldStart + oldLines - 1) }
        return nil
    }

    /// The lines with their old and new numbers.
    public var numberedLines: [DiffLine] { DiffLine.number(lines, oldStart: oldStart, newStart: newStart) }
}

/// A diff line as shown: its kind, its text without the mark, and its numbers on each side.
public struct DiffLine: Hashable, Sendable, Identifiable {
    public enum Kind: Hashable, Sendable {
        case context, added, removed
        /// `\ No newline at end of file`: on neither side.
        case note
    }

    /// Its place in the hunk.
    public var id: Int
    public var kind: Kind
    public var text: String
    public var old: Int?
    public var new: Int?

    public init(id: Int, kind: Kind, text: String, old: Int? = nil, new: Int? = nil) {
        self.id = id
        self.kind = kind
        self.text = text
        self.old = old
        self.new = new
    }

    /// Counts the lines of a hunk from its header: a context line moves both counters, an
    /// added line the new one, a removed line the old one, a note neither. A line without a
    /// known mark (an empty context line whose space was trimmed) reads as context.
    public static func number(_ lines: [String], oldStart: Int, newStart: Int) -> [DiffLine] {
        var old = oldStart
        var new = newStart
        var result: [DiffLine] = []
        result.reserveCapacity(lines.count)
        for (offset, raw) in lines.enumerated() {
            let mark = raw.first
            let rest = mark == nil ? "" : String(raw.dropFirst())
            switch mark {
            case "+":
                result.append(DiffLine(id: offset, kind: .added, text: rest, new: new))
                new += 1
            case "-":
                result.append(DiffLine(id: offset, kind: .removed, text: rest, old: old))
                old += 1
            case "\\":
                result.append(DiffLine(id: offset, kind: .note, text: rest.trimmingCharacters(in: .whitespaces)))
            case " ":
                result.append(DiffLine(id: offset, kind: .context, text: rest, old: old, new: new))
                old += 1
                new += 1
            default:
                result.append(DiffLine(id: offset, kind: .context, text: raw, old: old, new: new))
                old += 1
                new += 1
            }
        }
        return result
    }
}

/// One changed file of a pull request.
public struct PullRequestFile: Codable, Hashable, Sendable, Identifiable {
    public var path: String
    /// A renamed or copied file's path before.
    public var previousPath: String?
    public var status: FileChangeStatus
    public var additions: Int
    public var deletions: Int
    /// GitHub gives no diff for it: a binary file, or one too large.
    public var noPatch: Bool
    /// Its later hunks or lines were left out.
    public var truncated: Bool
    public var hunks: [DiffHunk]

    public var id: String { path }

    public init(
        path: String, previousPath: String? = nil, status: FileChangeStatus = .modified, additions: Int = 0,
        deletions: Int = 0, noPatch: Bool = false, truncated: Bool = false, hunks: [DiffHunk] = []
    ) {
        self.path = path
        self.previousPath = previousPath
        self.status = status
        self.additions = additions
        self.deletions = deletions
        self.noPatch = noPatch
        self.truncated = truncated
        self.hunks = hunks
    }

    enum CodingKeys: String, CodingKey {
        case path, status, additions, deletions, truncated, hunks
        case previousPath = "previous_path"
        case noPatch = "no_patch"
    }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        path = try values.decode(String.self, forKey: .path)
        previousPath = try? values.decodeIfPresent(String.self, forKey: .previousPath)
        status = (try? values.decodeIfPresent(FileChangeStatus.self, forKey: .status)) ?? .unknown
        additions = (try? values.decodeIfPresent(Int.self, forKey: .additions)) ?? 0
        deletions = (try? values.decodeIfPresent(Int.self, forKey: .deletions)) ?? 0
        noPatch = (try? values.decodeIfPresent(Bool.self, forKey: .noPatch)) ?? false
        truncated = (try? values.decodeIfPresent(Bool.self, forKey: .truncated)) ?? false
        hunks = ((try? values.decodeIfPresent([Lenient<DiffHunk>].self, forKey: .hunks)) ?? []).compactMap(\.value)
    }
}

/// `GET /dev/prs/{id}/files` (hub-api.md §7.1, feature `dev_pr_files`): a GitHub pull request's
/// changed files, read at its `head` commit.
public struct PullRequestFiles: Codable, Hashable, Sendable {
    /// The head commit the files were read at; a question about a hunk names it.
    public var head: String?
    public var base: String?
    /// How many files the PR changes, also those left out of `files`.
    public var changedFiles: Int
    /// More files than listed (only the first 300).
    public var truncated: Bool
    public var fetched: Date?
    public var files: [PullRequestFile]

    public init(
        head: String? = nil, base: String? = nil, changedFiles: Int? = nil, truncated: Bool = false, fetched: Date? = nil,
        files: [PullRequestFile] = []
    ) {
        self.head = head
        self.base = base
        self.changedFiles = changedFiles ?? files.count
        self.truncated = truncated
        self.fetched = fetched
        self.files = files
    }

    enum CodingKeys: String, CodingKey {
        case head, base, truncated, fetched, files
        case changedFiles = "changed_files"
    }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        head = (try? values.decodeIfPresent(String.self, forKey: .head))?.flatMap { $0.isEmpty ? nil : $0 }
        base = try? values.decodeIfPresent(String.self, forKey: .base)
        truncated = (try? values.decodeIfPresent(Bool.self, forKey: .truncated)) ?? false
        fetched = try? values.decodeIfPresent(Date.self, forKey: .fetched)
        files = ((try? values.decodeIfPresent([Lenient<PullRequestFile>].self, forKey: .files)) ?? []).compactMap(\.value)
        changedFiles = (try? values.decodeIfPresent(Int.self, forKey: .changedFiles)) ?? files.count
    }

    public var additions: Int { files.reduce(0) { $0 + $1.additions } }
    public var deletions: Int { files.reduce(0) { $0 + $1.deletions } }

    public func file(_ path: String) -> PullRequestFile? { files.first { $0.path == path } }
}
