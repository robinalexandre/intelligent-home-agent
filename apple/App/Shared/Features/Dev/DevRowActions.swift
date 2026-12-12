import HubCore
import HubDesign
import SwiftUI

// Row actions of DESIGN §4.3, given once: swipe, context menu, VoiceOver, the Mac's keys and the
// buttons of an unfolded row.

@MainActor
enum PRActions {
    static func leading(_ pr: PullRequest, _ actions: DevActions) -> [ItemAction] {
        if pr.attention {
            return [acknowledge(pr, actions)]
        }
        guard pr.isUnread else { return [] }
        return [
            ItemAction(DevCopy.string("dev.action.read"), symbol: "envelope.open", role: .primary, key: "e") {
                actions.quietly { actions.store.markRead(pr: pr.id) }
            },
        ]
    }

    static func trailing(_ pr: PullRequest, _ actions: DevActions) -> [ItemAction] {
        var list: [ItemAction] = []
        if pr.attention {
            list.append(ItemAction(DevCopy.string("dev.action.snooze"), symbol: "calendar.badge.clock", key: "s") {
                actions.router.open(.dev(.snoozePullRequest(id: pr.id)))
            })
        }
        if pr.ack != nil {
            list.append(reactivate(pr, actions))
        }
        list.append(pr.parked == nil ? park(pr, actions) : resume(pr, actions))
        if pr.hasFailedCI && !pr.status.isFinal {
            list.append(ItemAction(DevCopy.string("dev.action.diagnose"), symbol: "sparkles") {
                actions.router.open(.dev(.delegate(.init(kind: .pr, id: pr.id), mode: .diagnose)))
            })
        }
        if HubCapabilities.sendingToSessions, let request = SessionMessageDraftRequest.suggested(for: pr) {
            list.append(ItemAction(DevCopy.string("dev.action.send_to_session"), symbol: "paperplane") {
                actions.router.open(.dev(.sendToSession(request)))
            })
        }
        if !pr.attention {
            list.append(stopWatching(pr, actions))
        }
        return list
    }

    /// Every key of the row: its swipes, and "Ouvrir dans le navigateur" (O).
    static func keys(_ pr: PullRequest, _ actions: DevActions) -> [ItemAction] {
        leading(pr, actions) + trailing(pr, actions) + [openInBrowser(pr.devURL, actions)]
    }

    /// The buttons of the unfolded row: the state's primary action, then "Ouvrir".
    static func unfoldButtons(_ pr: PullRequest, _ actions: DevActions) -> [RowActionButtons.Item] {
        var items: [RowActionButtons.Item] = []
        if pr.attention {
            items.append(.init(DevCopy.string("dev.action.ack"), symbol: "bell.slash", prominent: true) { acknowledgeNow(pr, actions) })
        } else if pr.ack != nil {
            items.append(.init(DevCopy.string("dev.action.reactivate"), symbol: "bell", prominent: true) { reactivateNow(pr, actions) })
        } else if pr.parked != nil {
            items.append(.init(DevCopy.string("dev.action.resume"), symbol: "sun.max", prominent: true) { resumeNow(pr, actions) })
        } else if pr.isUnread {
            items.append(.init(DevCopy.string("dev.action.read"), symbol: "envelope.open", prominent: true) {
                actions.quietly { actions.store.markRead(pr: pr.id) }
            })
        }
        items.append(.init(pr.isWork ? DevCopy.string("dev.action.open_ado") : DevCopy.string("dev.action.open"), symbol: "safari") {
            actions.open(pr.devURL)
        })
        return items
    }

    static func acknowledge(_ pr: PullRequest, _ actions: DevActions) -> ItemAction {
        ItemAction(DevCopy.string("dev.action.ack"), symbol: "bell.slash", role: .primary, key: "a") {
            acknowledgeNow(pr, actions)
        }
    }

    static func reactivate(_ pr: PullRequest, _ actions: DevActions) -> ItemAction {
        ItemAction(DevCopy.string("dev.action.reactivate"), symbol: "bell") { reactivateNow(pr, actions) }
    }

    static func park(_ pr: PullRequest, _ actions: DevActions) -> ItemAction {
        ItemAction(DevCopy.string("dev.action.park"), symbol: "moon", key: "p") {
            actions.router.open(.dev(.park(pullRequest: pr.id)))
        }
    }

    static func resume(_ pr: PullRequest, _ actions: DevActions) -> ItemAction {
        ItemAction(DevCopy.string("dev.action.resume"), symbol: "sun.max", key: "p") { resumeNow(pr, actions) }
    }

    static func stopWatching(_ pr: PullRequest, _ actions: DevActions) -> ItemAction {
        ItemAction(DevCopy.string("dev.action.stop_watching"), symbol: "eye.slash", role: .destructive) {
            stopWatchingNow(pr, actions)
        }
    }

    // What the actions do, for the detail's buttons and menus.

    static func acknowledgeNow(_ pr: PullRequest, _ actions: DevActions) {
        actions.undoable(DevCopy.string("dev.toast.acked \(pr.ref)"), symbol: "bell.slash.fill") {
            actions.store.acknowledge(pr: pr.id, until: nil, note: nil, remindOn: nil)
        }
    }

    static func reactivateNow(_ pr: PullRequest, _ actions: DevActions) {
        actions.undoable(DevCopy.string("dev.toast.reactivated \(pr.ref)"), symbol: "bell.fill") {
            actions.store.unacknowledge(pr: pr.id)
        }
    }

    static func resumeNow(_ pr: PullRequest, _ actions: DevActions) {
        actions.undoable(DevCopy.string("dev.toast.resumed \(pr.ref)"), symbol: "sun.max.fill") {
            actions.store.unpark(pr: pr.id)
        }
    }

    /// `pop` leaves the PR's detail on iPhone when the action comes from it.
    static func stopWatchingNow(_ pr: PullRequest, _ actions: DevActions, pop: (() -> Void)? = nil) {
        let restore = actions.leave(.dev(.pullRequest(id: pr.id)), pop: pop)
        actions.undoable(DevCopy.string("dev.toast.stopped \(pr.ref)"), symbol: "eye.slash", undone: restore) {
            actions.store.stopWatching(pr: pr.id)
        }
    }
}

@MainActor
enum ReviewActions {
    static func leading(_ review: ReviewRequest, _ actions: DevActions) -> [ItemAction] {
        [openInBrowser(review.devURL, actions, primary: true)]
    }

    static func trailing(_ review: ReviewRequest, _ actions: DevActions) -> [ItemAction] {
        [
            ItemAction(DevCopy.string("dev.action.delegate"), symbol: "sparkles") {
                actions.router.open(.dev(.delegate(.init(kind: .review, id: review.id), mode: .review)))
            },
            ItemAction(DevCopy.string("dev.action.track"), symbol: "eye") { trackNow(review, actions) },
        ]
    }

    static func keys(_ review: ReviewRequest, _ actions: DevActions) -> [ItemAction] {
        leading(review, actions) + trailing(review, actions)
    }

    static func trackNow(_ review: ReviewRequest, _ actions: DevActions, pop: (() -> Void)? = nil) {
        let restore = actions.leave(.dev(.review(id: review.id)), pop: pop)
        actions.undoable(DevCopy.string("dev.toast.tracked \(review.ref)"), symbol: "eye.fill", undone: restore) {
            actions.store.track(review: review.id)
        }
    }
}

@MainActor
enum RecentActions {
    static func keys(_ recent: RecentPR, _ actions: DevActions) -> [ItemAction] {
        [openInBrowser(recent.devURL, actions)]
    }
}

@MainActor
enum RunActions {
    static func leading(_ run: Build, _ actions: DevActions) -> [ItemAction] {
        if run.ack != nil {
            return [
                ItemAction(DevCopy.string("dev.action.reactivate"), symbol: "bell", role: .primary) {
                    actions.undoable(DevCopy.string("dev.toast.run_reactivated \(run.runTitle)"), symbol: "bell.fill") {
                        actions.store.unacknowledge(run: run.id)
                    }
                },
            ]
        }
        guard run.status == .failed else { return [] }
        return [
            ItemAction(DevCopy.string("dev.action.ack"), symbol: "bell.slash", role: .primary, key: "a") {
                actions.undoable(DevCopy.string("dev.toast.run_acked \(run.runTitle)"), symbol: "bell.slash.fill") {
                    actions.store.acknowledge(run: run.id, note: nil)
                }
            },
        ]
    }

    static func trailing(_ run: Build, _ actions: DevActions, rerun: @escaping @MainActor () -> Void) -> [ItemAction] {
        var list: [ItemAction] = []
        if run.host == .github && !run.status.isRunning {
            list.append(ItemAction(DevCopy.string("dev.action.rerun"), symbol: "arrow.clockwise", perform: rerun))
        }
        if run.status == .failed {
            list.append(ItemAction(DevCopy.string("dev.action.diagnose"), symbol: "sparkles") {
                actions.router.open(.dev(.delegate(.init(kind: .build, id: run.id), mode: .diagnose)))
            })
        }
        if HubCapabilities.sendingToSessions, let request = SessionMessageDraftRequest.suggested(for: run) {
            list.append(ItemAction(DevCopy.string("dev.action.send_to_session"), symbol: "paperplane") {
                actions.router.open(.dev(.sendToSession(request)))
            })
        }
        list.append(openInBrowser(run.devURL, actions))
        return list
    }
}

@MainActor
enum IssueActions {
    static func leading(_ issue: TrackedIssue, _ actions: DevActions) -> [ItemAction] {
        guard issue.unread > 0 else { return [] }
        return [
            ItemAction(DevCopy.string("dev.action.read"), symbol: "envelope.open", role: .primary, key: "e") {
                markReadNow(issue, actions)
            },
        ]
    }

    static func trailing(_ issue: TrackedIssue, _ actions: DevActions) -> [ItemAction] {
        [
            ItemAction(DevCopy.string("dev.action.stop_watching"), symbol: "eye.slash", role: .destructive) {
                stopWatchingNow(issue, actions)
            },
            ItemAction(DevCopy.string("dev.action.open_github"), symbol: "safari", key: "o") {
                actions.open(issue.devURL)
            },
        ]
    }

    static func keys(_ issue: TrackedIssue, _ actions: DevActions) -> [ItemAction] {
        leading(issue, actions) + trailing(issue, actions)
    }

    static func unfoldButtons(_ issue: TrackedIssue, _ actions: DevActions) -> [RowActionButtons.Item] {
        var items: [RowActionButtons.Item] = []
        if issue.unread > 0 {
            items.append(.init(DevCopy.string("dev.action.read"), symbol: "envelope.open", prominent: true) { markReadNow(issue, actions) })
        }
        items.append(.init(DevCopy.string("dev.action.open_github"), symbol: "safari") { actions.open(issue.devURL) })
        return items
    }

    /// Like a PR's "Lu": no toast, the unread dot goes.
    static func markReadNow(_ issue: TrackedIssue, _ actions: DevActions) {
        actions.quietly { actions.store.markRead(issue: issue.id) }
    }

    static func stopWatchingNow(_ issue: TrackedIssue, _ actions: DevActions, pop: (() -> Void)? = nil) {
        let restore = actions.leave(.dev(.issue(id: issue.id)), pop: pop)
        actions.undoable(DevCopy.string("dev.toast.issue_stopped \(issue.ref)"), symbol: "eye.slash", undone: restore) {
            actions.store.dismiss(issue: issue.id)
        }
    }
}

@MainActor
private func openInBrowser(_ url: URL?, _ actions: DevActions, primary: Bool = false) -> ItemAction {
    ItemAction(
        primary ? DevCopy.string("dev.action.open") : DevCopy.string("dev.action.open_browser"), symbol: "safari",
        role: primary ? .primary : .neutral, key: "o"
    ) {
        actions.open(url)
    }
}
