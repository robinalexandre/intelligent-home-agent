import Foundation
import HubCore
import HubFixtures
import Testing

/// Each fixture's model. A new fixture without a line here fails `everyFixtureHasAModel`.
nonisolated(unsafe) private let models: [String: any Codable.Type] = [
    "device-me": DeviceResponse.self,
    "device-pair": PairResponse.self,
    "device-update": DeviceResponse.self,
    "device-push": DeviceResponse.self,
    "devices": DevicesResponse.self,
    "pairing-code": PairingCode.self,
    "notification": NotificationText.self,
    "push-alert": AlertPush.self,
    "push-alert-work": AlertPush.self,
    "push-silent": SilentPush.self,
    "settings": HubSettings.self,
    "settings-updated": HubSettings.self,
    // Written by hand from docs/hub-api.md §15.
    "location-zones": LocationZonesResponse.self,
    "location-tasks": ZoneTasksResponse.self,
    "location-history": LocationHistoryPage.self,
    "location-history-settings": LocationHistorySettings.self,
    // Written by hand from the follow-ups, sentinel and standing approvals of docs/hub-api.md
    // (hub_followups.py, hub_sentinel.py, hub_autonomy.py).
    "followups": FollowUpsResponse.self,
    "followups-settings": FollowUpSettings.self,
    "followup-updated": FollowUpResponse.self,
    "sentinel": SentinelOverview.self,
    "sentinel-devices": NetworkDevicesResponse.self,
    "sentinel-device": NetworkDeviceResponse.self,
    "autonomy": AutonomyOverview.self,
    "autonomy-settings": AutonomySettings.self,
    "autonomy-grant": GrantResponse.self,
    // Written by hand from the Mails screen of docs/hub-api.md §25 (hub_mail_automations.py).
    // Written by hand from the Accounts screen of docs/hub-api.md §28 (hub_accounts.py).
    "accounts": AccountsPage.self,
    "account": AccountResponse.self,
    "accounts-flow": SignInFlowResponse.self,
    "mail-automations-rules": MailRulesPage.self,
    "mail-automations-activity": MailActivityPage.self,
    "mail-automations-rule": MailRuleResponse.self,
    "mail-automations-undone": MailActionResponse.self,
    // Written by the server's own code (watches.py, a demo world run over a few days) for the
    // Watches screen of docs/hub-api.md §26.
    // The Activity screen of docs/hub-api.md §30.
    "goals": GoalsPage.self,
    "activity": ActivityPage.self,
    "projects": ProjectsPage.self,
    "watches": WatchesPage.self,
    "watches-empty": WatchesPage.self,
    "watch": WatchResponse.self,
    "watch-flights": WatchResponse.self,
    "watch-flat": WatchResponse.self,
    "watch-coffee": WatchResponse.self,
    "watch-hotel": WatchResponse.self,
    "watch-car": WatchResponse.self,
    // Written by hand from the mail_send contract (hub_mail_send.py): the mailboxes, the sends,
    // and an email waiting for its own tap, approved and held.
    "mail-send-accounts": MailSendAccounts.self,
    "mail-send-activity": MailSendActivity.self,
    "chat-proposals-email": ChatProposalsResponse.self,
    // Written by hand from the portrait and the dreams of docs/hub-api.md §21, §22
    // (hub_portrait.py, hub_dreams.py).
    "portrait": PortraitPage.self,
    "portrait-empty": PortraitPage.self,
    "portrait-memory-only": PortraitPage.self,
    "dreams": DreamsPage.self,
    "dreams-empty": DreamsPage.self,
    "dream-answered": NightResponse.self,
    // Written by hand from docs/hub-api.md §20 (hub_chat.py).
    "chat": ChatOverview.self,
    "chat-messages": ChatMessagesPage.self,
    "chat-sent": ChatSent.self,
    "chat-turn": ChatTurnResponse.self,
    "chat-proposals": ChatProposalsResponse.self,
    "chat-outcome": ChatOutcomeResponse.self,
    // Written by hand from the main channels of docs/hub-api.md.
    "main-channels": MainChannels.self,
    // GET /features and GET /to-connect of a hub with notes, push and a few features off.
    "features": FeatureList.self,
    "feature-settings-telegram": FeatureSheetAnswer.self,
    "feature-settings-home-assistant": FeatureSheetAnswer.self,
    "feature-settings-connectors": FeatureSheetAnswer.self,
    "handoff-trust": HandoffTrust.self,
    // Written by hand from docs/hub-api.md §31 (hub_browser_exits.py).
    "browser-exits": BrowserExits.self,
    "feature-settings-vault-bitwarden": FeatureSheetAnswer.self,
    "feature-settings-vault-onepassword": FeatureSheetAnswer.self,
    // A hub that serves its features without letting the app switch them, and predates the groups.
    "features-compat": FeatureList.self,
    "to-connect": ToConnectList.self,
    "server-bricks": ServerParts.self,
    "refresh": RefreshResponse.self,
    "overview": Overview.self,
    "overview-pro": Overview.self,
    "overview-perso": Overview.self,
    "overview-mac": Overview.self,
    "overview-dev-down": Overview.self,
    "overview-stale": Overview.self,
    "overview-empty": Overview.self,
    "reminders": RemindersResponse.self,
    "reminders-empty": RemindersResponse.self,
    "reminder": ReminderResponse.self,
    "reminder-plain": ReminderResponse.self,
    "reminder-created": ReminderResponse.self,
    "reminder-updated": ReminderResponse.self,
    "reminder-snoozed": ReminderResponse.self,
    "reminder-done": ReminderResponse.self,
    "reminder-done-today": ReminderResponse.self,
    "reminder-restored": ReminderResponse.self,
    "handoffs": HandoffsResponse.self,
    "handoffs-mac": HandoffsResponse.self,
    "handoffs-empty": HandoffsResponse.self,
    "handoff": HandoffResponse.self,
    "handoff-created": HandoffResponse.self,
    "handoff-updated": HandoffResponse.self,
    "handoff-done": HandoffResponse.self,
    "handoff-canceled": HandoffResponse.self,
    "handoff-restored": HandoffResponse.self,
    "handoff-launched": HandoffResponse.self,
    "handoff-rescopable": HandoffResponse.self,
    "handoff-rescoped": HandoffResponse.self,
    "handoff-moved": HandoffResponse.self,
    "handoff-copied": HandoffResponse.self,
    "repos": ReposResponse.self,
    "handoff-replied": HandoffResponse.self,
    "handoff-sent-to-assistant": HandoffAssistantResponse.self,
    "handoff-draft": HandoffDraft.self,
    "tasks": TasksResponse.self,
    "tasks-empty": TasksResponse.self,
    "task-skipped": TaskResponse.self,
    "task-canceled": TaskResponse.self,
    "task-moved": TaskResponse.self,
    "dev": DevActivity.self,
    "dev-stale": DevActivity.self,
    "dev-empty": DevActivity.self,
    "dev-build": BuildDetail.self,
    "dev-build-no-steps": BuildDetail.self,
    "dev-build-acked": BuildResponse.self,
    "dev-build-unacked": BuildResponse.self,
    "dev-build-rerun": BuildResponse.self,
    "dev-check-job": CheckJob.self,
    "dev-check-job-passed": CheckJob.self,
    "dev-pr-acked": PRResponse.self,
    "dev-pr-unacked": PRResponse.self,
    "dev-pr-parked": PRResponse.self,
    "dev-pr-parked-no-reason": PRResponse.self,
    "dev-pr-read": PRResponse.self,
    "dev-pr-unparked": PRResponse.self,
    "dev-pr-approved": PRResponse.self,
    "dev-pr-merged": PRResponse.self,
    "dev-check-rerun": PRResponse.self,
    "dev-prs-ack-all": PRsResponse.self,
    "dev-issue-read": IssueResponse.self,
    "dev-review-tracked": PRResponse.self,
    // Written by hand from the followed repositories of docs/hub-api.md §29 (hub_repos.py), and
    // a GitLab section of the dev activity (API level 4).
    "dev-accounts": DevAccountsPage.self,
    "dev-accounts-newer": DevAccountsPage.self,
    "dev-account-created": DevAccountCreated.self,
    "dev-account-poll": DeviceSignInPoll.self,
    "dev-account-repos": ProviderReposPage.self,
    "dev-repos": FollowedReposPage.self,
    "dev-repo": FollowedRepoResponse.self,
    "dev-gitlab": DevActivity.self,
    "sessions": SessionsPage.self,
    "sessions-empty": SessionsPage.self,
    "sessions-automation": SessionsPage.self,
    "sessions-facets": SessionFacets.self,
    "session": SessionDetail.self,
    "session-messages": MessagesPage.self,
    "session-messages-agent": MessagesPage.self,
    "sessions-search": SessionSearch.self,
    "sessions-search-empty": SessionSearch.self,
    "sessions-ingest": IngestResult.self,
    "sessions-open": OpenSessions.self,
    "guides": GuidesResponse.self,
    "guides-empty": GuidesResponse.self,
    "guide-workout": GuideResponse.self,
    "guide-recipe": GuideResponse.self,
    "guide-steps": GuideResponse.self,
    "guide-updated": GuideSaved.self,
    "guide-restored": GuideSaved.self,
    "assistant-request": AssistantRequestResponse.self,
    "assistant-request-done": AssistantRequestResponse.self,
    "log": LogDetail.self,
    "log-created": LogResponse.self,
    "log-updated": LogResponse.self,
    "logs": LogsPeriod.self,
    "logs-empty": LogsPeriod.self,
    "exercise-history": ExerciseHistory.self,
    "meals": MealsDay.self,
    "meals-empty": MealsDay.self,
    "meals-estimating": MealsDay.self,
    "meals-estimate-failed": MealsDay.self,
    "meal-created": MealResponse.self,
    "meal-updated": MealResponse.self,
    "meal-estimating": MealResponse.self,
    "meal-estimate-corrected": MealResponse.self,
    "meal-from-recipe": MealResponse.self,
    "meals-advised": MealsDay.self,
    "meals-advice-stale": MealsDay.self,
    "meal-advice-asked": MealAdviceResponse.self,
    // Written by hand from docs/hub-api.md §14.4 until B15 ships the routes.
    "kb-graph": KBGraphResponse.self,
    "kb-note": KBNoteDetail.self,
    "error-changed-elsewhere": ErrorBody.self,
    "error-disabled": ErrorBody.self,
    "error-gap": ErrorBody.self,
    "error-guide-changed": ErrorBody.self,
    "error-host-refused": ErrorBody.self,
    "error-host-unreachable": ErrorBody.self,
    "error-not-github": ErrorBody.self,
    "error-invalid": ErrorBody.self,
    "error-not-editable": ErrorBody.self,
    "error-not-found": ErrorBody.self,
    "error-rate-limited": ErrorBody.self,
    "error-runs-by-itself": ErrorBody.self,
    "error-too-large": ErrorBody.self,
    "error-unauthorized": ErrorBody.self,
    "error-upstream": ErrorBody.self,
]

@Test func everyFixtureHasAModel() {
    let names = Fixtures.names
    #expect(names.count >= 110)
    #expect(Set(names).subtracting(models.keys).isEmpty, "fixtures without a model")
    #expect(Set(models.keys).subtracting(names).isEmpty, "models without a fixture")
}

@Test(arguments: models.keys.sorted())
func fixtureDecodes(_ name: String) throws {
    _ = try decode(name)
}

/// Decoding then encoding again keeps every key and value of the server's answer: the model
/// drops no field, misspells no key and knows every enum value the server sends.
@Test(arguments: models.keys.sorted().filter { !newerServer.contains($0) })
func fixtureSurvivesARoundTrip(_ name: String) throws {
    let original = try HubJSON.decode(JSONValue.self, from: Fixtures.data(name))
    let model = try decode(name)
    let again = try HubJSON.decode(JSONValue.self, from: HubJSON.encode(model))
    var differences: [String] = []
    compare(original, again, at: name, into: &differences)
    #expect(differences.isEmpty, "\(differences.joined(separator: "\n"))")
}

/// Answers of a server newer than this build, with values and shapes it does not know: they
/// decode, but what was unknown is read as unknown or left out, so they never round-trip.
private let newerServer: Set<String> = ["dev-accounts-newer", "projects"]

/// The fields the server answers `null` for in some states (`| None` in hub_dev.py,
/// hub_sessions.py, hub_notes.py, hub_overview.py), as `parent.key`: every such key under an
/// object (or the objects of a list) reached by `parent`.
private let nullable: [String: Set<String>] = [
    "parked": ["at", "why"],
    "ack": ["at", "until"],
    "prs": ["updated", "checked", "after", "waiting_for", "note", "auto"],
    "pr": ["updated", "checked", "after", "waiting_for", "note", "auto"],
    "builds": ["queued", "started", "ended"],
    "build": ["queued", "started", "ended"],
    "reviews": ["updated"],
    "issues": ["updated", "closed"],
    "issue": ["updated", "closed"],
    // The sessions of the overview, and the guesses of the portrait (§21).
    "recent": ["ended", "came_true"],
    "checks": ["link"],
    "changes": ["author", "file", "excerpt"],
    "attention": ["ref", "host", "at"],
    "running": ["ref", "host", "at"],
    "news": ["ref", "host", "at"],
    "since_yesterday": ["ref", "host", "at"],
    "ready": ["ref", "host", "at"],
    "sessions": [
        "title", "repo", "worktree", "branch", "last_prompt", "entrypoint", "version", "started_at", "last_at",
    ],
    "recent_sessions": ["title", "repo", "worktree", "branch", "last_prompt", "started_at", "last_at"],
    "session": ["title", "repo", "worktree", "branch", "last_prompt", "entrypoint", "version", "last_at"],
    "messages": [
        "ts", "text", "origin", "tools", "agent", "duration_ms",
        "transcript", "turn", "device", "reply_to", "mark", "choice",
    ],
    "tools": ["name", "label", "ok", "agent"],
    "agents": ["type", "description", "launched_at_index"],
    "outline": ["ts"],
    "hits": ["ts"],
    "github": ["refreshed_at", "refreshed_by"],
    "ado": ["refreshed_at", "refreshed_by"],
    "gitlab": ["refreshed_at", "refreshed_by"],
    // The followed repositories (§29); their "accounts" and "account" are with the Accounts screen's below.
    "repos": ["added", "description", "pushed_at", "followed"],
    "repo": ["added"],
    "followed": ["added"],
    "notes": ["refreshed_at", "refreshed_by", "commit"],
    "machines": ["last_upload_at"],
    // The paired apps (§2.3) and the sentinel's network devices share these two keys.
    "devices": ["machine", "app_version", "last_seen_at", "revoked_at", "label", "connection", "ip", "first_seen", "last_seen"],
    "device": [
        "machine", "app_version", "last_seen_at", "revoked_at", "label", "connection", "ip", "first_seen", "last_seen",
        "verification_uri_complete",
    ],
    "followups": ["name", "sent_at", "account", "due", "asked_at", "closed_at"],
    "followup": ["name", "sent_at", "account", "due", "asked_at", "closed_at"],
    // The sentinel's rules (§16) and the Mails screen's (§25).
    "rules": [
        "missing", "last_check", "last_error",
        "folder", "to_account", "sender", "domain", "created_at", "last_used_at", "last",
    ],
    "rule": ["folder", "to_account", "sender", "domain", "created_at", "last_used_at", "last"],
    "last": ["at"],
    // The Mails screen's offers (§25) and a watch's (§26).
    "offers": ["sender", "price", "available"],
    // The Activity screen (§30): a figure no source gives is null, and so is a body goal's period.
    "goals": ["label", "start", "period"],
    "progress": ["value", "fraction", "period", "elapsed"],
    "days": ["sessions", "minutes", "steps", "active_minutes"],
    "week": ["sessions"],
    // The Watches screen (§26).
    "watches": ["best", "change", "last_run", "next_run"],
    "watch": ["best", "change", "last_run", "next_run", "created"],
    "criteria": ["max_price", "radius_km"],
    "alerts": ["drop_percent", "below"],
    "sites": ["checked"],
    "activity": ["rule_id", "folder", "to_account", "at", "undone_at"],
    "action": ["rule_id", "folder", "to_account", "at", "undone_at"],
    "grants": ["created_at", "last_used_at"],
    "grant": ["created_at", "last_used_at"],
    "counting": ["last_at"],
    "declined": ["declined_at"],
    "estimate": ["at", "by", "fat_g", "carbs_g"],
    "suggestions": ["recipe"],
    "handoffs": ["assistant_job"],
    "handoff": ["assistant_job"],
    "job": ["conclusion", "started", "completed", "url"],
    "steps": ["started", "completed"],
    "log": ["step"],
    // An assistant request's, and a computer's request to run what the hub signs (§6.2).
    "request": ["finished_at", "requested_at", "requested_by", "closed_at"],
    "computers": ["request"],
    // A connector signed in from the app (§2.10).
    "signed_in": ["account", "at"],
    "stays": ["accuracy_m", "zone", "address"],
    // The portrait and the dreams (§21, §22).
    "portrait": ["adopted", "waiting"],
    "adopted": ["since"],
    "waiting": ["night", "what_moved"],
    "sections": ["title"],
    "facts": ["since", "until", "answer"],
    "last_night": ["text", "proposal", "told_at", "answer", "idea"],
    "nights": ["text", "proposal", "told_at", "answer", "idea"],
    "night": ["text", "proposal", "told_at", "answer", "idea"],
    "idea": ["told_at", "taken", "answer"],
    // The chat (§20).
    "thread": ["turn", "since", "progress"],
    "threads": ["turn", "since", "progress"],
    "turn": ["reply", "started_at", "finished_at"],
    "choice": ["answered", "thread"],
    "message": ["transcript", "turn", "device", "reply_to", "mark", "choice"],
    "items": ["note", "email", "hold", "undo_until"],
    "done": ["note"],
    "proposals": ["message", "email", "hold", "undo_until"],
    // Sending emails (`mail_send`), the Accounts screen (§28) and the followed repositories (§29)
    // all have "accounts".
    "accounts": ["why", "error", "added_at", "org", "login", "added"],
    "sends": ["at", "error", "sent_copy", "draft"],
    "attachments": ["size"],
    "providers": ["password_services", "help_url", "imap", "smtp", "oauth"],
    "account": ["error", "added_at", "org", "login", "added"],
    "calendars": ["color"],
    "services": ["mail", "calendar", "contacts"],
    "oauth": ["app"],
    "flow": ["expires_at", "authorize_url", "user_code", "verification_uri", "account", "error"],
]

private func withNulls(_ value: JSONValue, under parent: String? = nil) -> JSONValue {
    switch value {
    case .object(let fields):
        let nulled = parent.flatMap { nullable[$0] } ?? []
        var out: [String: JSONValue] = [:]
        for (key, field) in fields {
            out[key] = nulled.contains(key) ? .null : withNulls(field, under: key)
        }
        return .object(out)
    case .array(let items):
        return .array(items.map { withNulls($0, under: parent) })
    default:
        return value
    }
}

/// Every key the server can send `null` is `null` at once: the models still decode.
@Test(arguments: models.keys.sorted())
func fixtureDecodesWithEveryNullableKeyNull(_ name: String) throws {
    let type = try #require(models[name])
    let original = try HubJSON.decode(JSONValue.self, from: Fixtures.data(name))
    let nulled = withNulls(original)
    _ = try HubJSON.decode(type, from: HubJSON.encode(nulled))
}

private func decode(_ name: String) throws -> any Codable {
    let type = try #require(models[name])
    return try HubJSON.decode(type, from: Fixtures.data(name))
}

private func compare(_ original: JSONValue, _ again: JSONValue, at path: String, into differences: inout [String]) {
    switch (original, again) {
    case let (.object(lhs), .object(rhs)):
        for (key, value) in lhs {
            guard let other = rhs[key] else {
                if value != .null { differences.append("\(path).\(key) dropped") }
                continue
            }
            compare(value, other, at: "\(path).\(key)", into: &differences)
        }
        for key in rhs.keys where lhs[key] == nil {
            differences.append("\(path).\(key) added")
        }
    case let (.array(lhs), .array(rhs)):
        guard lhs.count == rhs.count else {
            differences.append("\(path): \(lhs.count) items became \(rhs.count)")
            return
        }
        for (i, pair) in zip(lhs, rhs).enumerated() {
            compare(pair.0, pair.1, at: "\(path)[\(i)]", into: &differences)
        }
    case let (.string(lhs), .string(rhs)) where lhs != rhs:
        // An instant written with an offset (`+00:00`) comes back with a `Z`: the same moment.
        if let a = Instant.parse(lhs), let b = Instant.parse(rhs), a == b, lhs.contains("T") { return }
        differences.append("\(path): \(original) became \(again)")
    default:
        if original != again {
            differences.append("\(path): \(original) became \(again)")
        }
    }
}
