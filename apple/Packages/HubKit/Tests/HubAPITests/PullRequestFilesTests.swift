import Foundation
import HubCore
import Testing

@testable import HubAPI

@Suite("A pull request's changed files and their hunks")
struct PullRequestFilesTests {
    @Test("The route reads one PR's files, its id one segment")
    func route() {
        let endpoint = Routes.Dev.files(pr: "widgets-412-ab12cd34")
        #expect(endpoint.routeDescription == "GET /dev/prs/widgets-412-ab12cd34/files")
        #expect(endpoint.body == nil)
    }

    @Test("The answer is read leniently: an unknown status falls back, missing fields take their defaults")
    func decoding() throws {
        let body = #"""
            {"head": "0123456789abcdef0123456789abcdef01234567", "base": "main", "changed_files": 312, "truncated": true,
             "fetched": "2026-12-12T10:00:00Z", "later": [1],
             "files": [
               {"path": "src/app.py", "previous_path": null, "status": "modified", "additions": 3, "deletions": 2,
                "no_patch": false, "truncated": false,
                "hunks": [{"index": 0, "old_start": 1, "old_lines": 3, "new_start": 1, "new_lines": 4, "section": "def main():",
                           "lines": [" import os", "-x = 1", "+x = 2", "+y = 3", "\\ No newline at end of file"], "later": true}]},
               {"path": "logo.png", "status": "a_newer_status", "no_patch": true},
               {"path": "docs/new.md", "previous_path": "docs/old.md", "status": "renamed",
                "hunks": [{"index": 0, "lines": []}, {"no_index": 1}]},
               {"no_path": true}
             ]}
            """#
        let files = try HubJSON.decode(PullRequestFiles.self, from: Data(body.utf8))
        #expect(files.head == "0123456789abcdef0123456789abcdef01234567" && files.base == "main")
        #expect(files.changedFiles == 312 && files.truncated && files.fetched != nil)
        #expect(files.files.map(\.path) == ["src/app.py", "logo.png", "docs/new.md"])
        let app = try #require(files.file("src/app.py"))
        #expect(app.status == .modified && app.additions == 3 && app.deletions == 2 && !app.noPatch)
        #expect(app.hunks.first?.section == "def main():" && app.hunks.first?.lines.count == 5)
        let logo = try #require(files.file("logo.png"))
        #expect(logo.status == .unknown && logo.noPatch && logo.hunks.isEmpty && logo.additions == 0 && !logo.truncated)
        let renamed = try #require(files.file("docs/new.md"))
        #expect(renamed.previousPath == "docs/old.md" && renamed.status == .renamed && renamed.hunks.count == 1)
        #expect(files.additions == 3 && files.deletions == 2)

        let bare = try HubJSON.decode(PullRequestFiles.self, from: Data(#"{"files": [{"path": "a"}]}"#.utf8))
        #expect(bare.head == nil && bare.changedFiles == 1 && !bare.truncated && bare.files.first?.status == .unknown)
    }

    @Test("Line numbers come from the hunk header: context moves both sides, + the new, - the old, a note neither")
    func numbering() {
        let hunk = DiffHunk(
            index: 0, oldStart: 10, oldLines: 4, newStart: 12, newLines: 4,
            lines: [" a", "-b", "-c", "+B", "+C", "\\ No newline at end of file", " d", ""])
        let lines = hunk.numberedLines
        #expect(lines.map(\.kind) == [.context, .removed, .removed, .added, .added, .note, .context, .context])
        #expect(lines.map(\.old) == [10, 11, 12, nil, nil, nil, 13, 14])
        #expect(lines.map(\.new) == [12, nil, nil, 13, 14, nil, 15, 16])
        #expect(lines.map(\.text) == ["a", "b", "c", "B", "C", "No newline at end of file", "d", ""])
        #expect(lines.map(\.id) == Array(0..<8))
        #expect(hunk.lineRange == 12...15)
    }

    @Test("A new file's hunk starts from zero on the old side; a removed file's covers old lines only")
    func edges() {
        let added = DiffHunk(index: 0, oldStart: 0, oldLines: 0, newStart: 1, newLines: 2, lines: ["+one", "+two"])
        #expect(added.numberedLines.map(\.new) == [1, 2] && added.numberedLines.allSatisfy { $0.old == nil })
        #expect(added.lineRange == 1...2)
        let removed = DiffHunk(index: 0, oldStart: 1, oldLines: 2, newStart: 0, newLines: 0, lines: ["-one", "-two"])
        #expect(removed.numberedLines.map(\.old) == [1, 2])
        #expect(removed.lineRange == 1...2)
        #expect(DiffHunk(index: 0, oldStart: 0, oldLines: 0, newStart: 0, newLines: 0).lineRange == nil)
    }

    @Test("Only a hub that lists dev_pr_files, with dev, serves the files; asking about a hunk also needs dev_to_session")
    func gating() {
        #expect(HubAbout(features: ["dev", "dev_pr_files"]).readsPullRequestFiles)
        #expect(!HubAbout(features: ["dev", "dev_pr_files"]).asksSessionsAboutHunks)
        #expect(HubAbout(features: ["dev", "sessions", "dev_to_session", "dev_pr_files"]).asksSessionsAboutHunks)
        // An older hub: dev_to_session without the files.
        #expect(!HubAbout(features: ["dev", "sessions", "dev_to_session"]).readsPullRequestFiles)
        #expect(!HubAbout(features: ["dev", "sessions", "dev_to_session"]).asksSessionsAboutHunks)
        #expect(!HubAbout(features: ["dev_pr_files"]).readsPullRequestFiles)
        #expect(!HubAbout().readsPullRequestFiles)
        #expect(HubFeature(rawValue: "dev_pr_files") == .devPrFiles)
    }
}
