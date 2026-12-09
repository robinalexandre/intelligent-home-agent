import Foundation
import HubCore
import HubDesign

/// The French words of the Dev screens, from `Dev.xcstrings` (ARCHITECTURE §10).
enum DevCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Dev", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    /// A key built at run time (`dev.section.<name>`), with no argument.
    static func named(_ key: String) -> String {
        String(localized: String.LocalizationValue(key), table: "Dev", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    // MARK: Waiting phrases (DESIGN §6.2)

    /// "CI à réparer", "Attend la fusion de #398"; the server's English words for a code this
    /// build does not know.
    static func waiting(_ pr: PullRequest) -> String {
        switch pr.waitingCode {
        case .conflictFix: string("dev.waiting.conflict_fix")
        case .ciRequeue: string("dev.waiting.ci_requeue")
        case .ciFix: string("dev.waiting.ci_fix")
        case .changesFromUs: string("dev.waiting.changes_from_us")
        case .mergeFirst:
            if let number = pr.waitingFor ?? pr.after {
                string("dev.waiting.merge_first \(number)")
            } else {
                string("dev.waiting.merge_first.unknown")
            }
        case .ci: string("dev.waiting.ci")
        case .review: string("dev.waiting.review")
        case .reviewThenCIRequeue: string("dev.waiting.review_then_ci_requeue")
        case .merge: string("dev.waiting.merge")
        case .merged, .completed: string("dev.waiting.merged")
        case .closed: string("dev.waiting.closed")
        case .abandoned: string("dev.waiting.abandoned")
        case .unknown: pr.waiting
        }
    }

    static func status(_ status: PRStatus) -> String {
        switch status {
        case .merged, .completed: string("dev.waiting.merged")
        case .abandoned: string("dev.waiting.abandoned")
        case .closed: string("dev.waiting.closed")
        case .open, .active, .unknown: string("dev.pr.open")
        }
    }

    // MARK: CI and checks

    static func check(_ state: CheckState) -> String {
        switch state {
        case .passed: string("dev.check.passed")
        case .failed: string("dev.check.failed")
        case .broken: string("dev.check.broken")
        case .expired: string("dev.check.expired")
        case .skipped: string("dev.check.skipped")
        case .queued: string("dev.check.queued")
        case .running: string("dev.check.running")
        case .unknown: string("dev.check.unknown")
        }
    }

    /// "CI échouée · 1 optionnelle échouée".
    static func ciSummary(_ pr: PullRequest) -> String {
        let optionalFailed = pr.checks.filter { !$0.required && ($0.state == .failed || $0.state == .broken) }.count
        let requiredFailed = pr.checks.filter { $0.required && ($0.state == .failed || $0.state == .broken || $0.state == .expired) }.count
        var head: String
        switch pr.ciState {
        case .failed: head = string("dev.ci.failed")
        case .green: head = string("dev.ci.green")
        case .running: head = string("dev.ci.running")
        case .none: return string("dev.ci.none")
        case .unknown: head = pr.ci
        }
        if pr.ciState == .failed, requiredFailed == 0, optionalFailed > 0 { head = string("dev.ci.green_required") }
        guard optionalFailed > 0 else { return head }
        return head + " · " + string("dev.ci.optional_failed \(optionalFailed)")
    }

    static func vote(_ vote: VoteValue) -> String {
        switch vote {
        case .approved: string("dev.vote.approved")
        case .approvedWithSuggestions: string("dev.vote.approved_suggestions")
        case .waitingForAuthor: string("dev.vote.waiting_author")
        case .rejected: string("dev.vote.rejected")
        case .changesRequested: string("dev.vote.changes_requested")
        case .unknown: string("dev.vote.unknown")
        }
    }

    // MARK: Pipelines

    static func run(_ status: BuildStatus) -> String {
        switch status {
        case .queued: string("dev.run.queued")
        case .running: string("dev.run.running")
        case .succeeded: string("dev.run.succeeded")
        case .partiallySucceeded: string("dev.run.partially")
        case .failed: string("dev.run.failed")
        case .canceled: string("dev.run.canceled")
        case .unknown: string("dev.run.unknown")
        }
    }

    static func trigger(_ trigger: BuildTrigger) -> String {
        switch trigger {
        case .manual: string("dev.run.trigger.manual")
        case .push: string("dev.run.trigger.push")
        case .unknown: string("dev.run.trigger.unknown")
        }
    }

    static func step(_ state: StepState) -> String {
        switch state {
        case .succeeded: string("dev.step.succeeded")
        case .issues: string("dev.step.issues")
        case .failed: string("dev.step.failed")
        case .canceled: string("dev.step.canceled")
        case .skipped: string("dev.step.skipped")
        case .running: string("dev.step.running")
        case .queued: string("dev.step.queued")
        case .unknown: string("dev.step.unknown")
        }
    }

    /// A GitHub Actions step's state, in the words of a pipeline's steps.
    static func jobStep(_ state: JobState) -> String {
        switch state {
        case .passed: string("dev.step.succeeded")
        case .failed: string("dev.step.failed")
        case .canceled: string("dev.step.canceled")
        case .skipped: string("dev.step.skipped")
        case .running: string("dev.step.running")
        case .queued: string("dev.step.queued")
        case .unknown: string("dev.step.unknown")
        }
    }

    // MARK: Issues

    /// "ouverte", "fermée (terminée)", "fermée (non planifiée)".
    static func issueState(_ issue: TrackedIssue) -> String {
        switch (issue.state, issue.reason) {
        case (.open, _): string("dev.issue.open")
        case (.closed, "completed"): string("dev.issue.closed.completed")
        case (.closed, "not planned"): string("dev.issue.closed.not_planned")
        default: string("dev.issue.closed")
        }
    }

    // MARK: Notes the server keeps in English

    /// "opened by you" → "ouverte par toi"; a note this build does not know, as the server wrote it.
    static func trackingNote(_ pr: PullRequest) -> String? {
        guard let note = pr.note, !note.isEmpty else { return nil }
        switch pr.trackingNote {
        case .opened: return string("dev.note.opened")
        case .approved: return string("dev.note.approved")
        case .assigned: return string("dev.note.assigned")
        case .reviewRequested: return string("dev.note.review_requested")
        case nil: return note
        }
    }

    // MARK: Shared words

    static var work: String { CommonCopy.string("source.work") }
    static var github: String { CommonCopy.string("source.github") }

    static var gitlab: String { string("dev.host.gitlab") }

    /// A host this build does not know is named neutrally, as "the host".
    static func host(_ host: DevHost) -> String {
        switch host {
        case .github: github
        case .ado: work
        case .gitlab: gitlab
        case .unknown: string("dev.host.unknown")
        }
    }

    /// The capsule a row carries beside its title: GitHub is the default and carries none.
    static func capsules(_ host: DevHost) -> [String] {
        switch host {
        case .github, .unknown: []
        case .ado: [work]
        case .gitlab: [gitlab]
        }
    }
}
