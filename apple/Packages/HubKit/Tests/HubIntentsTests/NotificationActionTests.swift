import Foundation
import HubAPI
import HubCore
import HubFixtures
import HubStore
import Testing

@testable import HubIntents

private let paris = TimeZone(identifier: "Europe/Paris")!

/// Thursday 26 November 2026, 15:30:20 in Paris.
private let now = Date(timeIntervalSince1970: 1_795_703_420)

private func payload(_ kind: PushKind, _ id: String? = "item-1", url: String? = nil) -> PushPayload {
    PushPayload(notificationID: "n_1", kind: kind, id: id, space: .pro, url: url)
}

private func write(_ plan: NotificationActionPlan) -> NotificationWrite? {
    if case .write(let write) = plan { return write }
    return nil
}

private func body(_ write: NotificationWrite?) -> [String: Any] {
    guard let data = write?.descriptor.body else { return [:] }
    return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
}

@Suite("Notification categories")
struct NotificationCategoryTests {
    @Test func everyServerKindHasACategory() {
        for kind in PushKind.allCases where kind != .unknown {
            #expect(NotificationCategory(kind: kind) != nil, "\(kind)")
        }
    }

    @Test func buttonsFollowTheDesignTable() {
        #expect(NotificationCategory.prAttention.actions == [.open, .acknowledge, .acknowledgeUntilTomorrow, .sendToSession])
        #expect(NotificationCategory.prComment.actions == [.open, .markRead, .sendToSession])
        #expect(NotificationCategory.runFailed.actions == [.open, .acknowledge, .sendToSession])
        #expect(NotificationCategory.prReady.actions == [.merge, .open])
        #expect(NotificationCategory.handoffNeedsYou.actions == [.reply, .open])
        #expect(NotificationCategory.reminderDue.actions.first == .done)
        #expect(NotificationCategory.reminderDueRepeating.actions.first == .doneForToday)
        #expect(NotificationCategory.prFinal.actions.isEmpty)
        #expect(NotificationCategory.timerDone.actions == [.stopTimer, .addMinute])
    }

    /// A deployment waiting for the user's review only opens: the review sheet names the
    /// environments and the commit before anything is sent. It needs the hub's `dev_deployments`.
    @Test func aWaitingDeploymentOpensItsReview() {
        #expect(PushKind(rawValue: "deploy.waiting") == .deployWaiting)
        #expect(PushKind.deployWaiting.category == .deployWaiting && PushCategory.deployWaiting.isOnByDefault)
        #expect(NotificationCategory(kind: .deployWaiting) == .deployWaiting)
        #expect(NotificationCategory.deployWaiting.actions == [.open] && NotificationCategory.deployWaiting.space == .pro)
        #expect(NotificationCategory.deployWaiting.feature == .devDeployments)
        #expect(NotificationCategory.deployWaiting.actions(offering: { $0 != .devDeployments }).isEmpty)
        #expect(PushKind.deployWaiting.refreshedList == .dev)
        guard case .open(let url) = NotificationActionPlanner().plan(.open, payload: payload(.deployWaiting, "d_1a2b3c4d")) else {
            Issue.record("Ouvrir opens the deployment")
            return
        }
        #expect(url?.absoluteString == "hub://deployment/d_1a2b3c4d")
    }

    @Test func buttonsAreInFrenchAndIdentifiersAreUnique() {
        #expect(NotificationAction.done.title == "Fait")
        #expect(NotificationAction.acknowledgeUntilTomorrow.title == "Reporter à demain")
        #expect(NotificationAction.reply.textInput?.button == "Envoyer")
        #expect(NotificationCopy.outboxLabel(.done, about: "Appeler le comptable") == "Fait · Appeler le comptable")
        #expect(NotificationAction.doneForToday.title == "Fait pour aujourd’hui")
        #expect(NotificationCopy.failureTitle == "Échec de l’envoi")
        #expect(NotificationCopy.failureBody(.changedElsewhere(current: nil)) == "Modifié ailleurs entre-temps. Ouvre-le pour voir la dernière version.")
        #expect(NotificationCopy.failureBody(.offline) == "Hors ligne.")
        for action in NotificationAction.allCases {
            #expect(!action.title.hasPrefix("notifications."), "\(action)")
        }
        #expect(Set(NotificationAction.allCases.map(\.rawValue)).count == NotificationAction.allCases.count)
    }

    @Test func proWritesWaitForUnlockAndRemindersDoNot() {
        #expect(NotificationAction.acknowledge.needsUnlock && NotificationAction.reply.needsUnlock)
        #expect(!NotificationAction.done.needsUnlock && !NotificationAction.stopTimer.needsUnlock)
        #expect(NotificationAction.merge.opensApp && !NotificationAction.acknowledge.opensApp)
    }

    @Test func aTapOpensTheServerLinkOrOneBuiltFromTheItem() {
        #expect(payload(.prAttention, url: "hub://pr/widgets-412").openURL?.absoluteString == "hub://pr/widgets-412")
        #expect(payload(.runFailed, "widgets-9").openURL?.absoluteString == "hub://run/widgets-9")
        #expect(payload(.reminderDue, "2026-11-20-appeler").openURL?.absoluteString == "hub://reminder/2026-11-20-appeler")
        #expect(payload(.reviewRequested, "widgets-77").openURL?.absoluteString == "hub://review/widgets-77")
        #expect(payload(.mealEstimated, "2026-11-26").openURL?.absoluteString == "hub://meals/2026-11-26")
        #expect(payload(.deployWaiting, "d_1a2b3c4d").openURL?.absoluteString == "hub://deployment/d_1a2b3c4d")
        #expect(payload(.deployWaiting, "x", url: "hub://deployment/d_1a2b3c4d").openURL?.absoluteString == "hub://deployment/d_1a2b3c4d")
        #expect(payload(.prAttention, nil).openURL == nil)
        #expect(payload(.prAttention, "x", url: "https://evil.example").openURL?.absoluteString == "hub://pr/x")
    }
}

@Suite("Notification action plans")
struct NotificationActionPlanTests {
    let planner = NotificationActionPlanner(now: now, timeZone: paris)

    @Test func pullRequestButtons() {
        let ack = write(planner.plan(.acknowledge, payload: payload(.prAttention), title: "widgets #412"))
        #expect(ack?.route == "PUT /dev/prs/item-1/ack")
        #expect(ack?.label == "Acquitter · widgets #412")
        let later = write(planner.plan(.acknowledgeUntilTomorrow, payload: payload(.prAttention)))
        #expect(body(later)["until"] as? String == "2026-11-27")
        #expect(write(planner.plan(.markRead, payload: payload(.prComment)))?.route == "POST /dev/prs/item-1/read")
    }

    @Test func runIssueAndHandoffButtons() {
        #expect(write(planner.plan(.acknowledge, payload: payload(.runFailed)))?.route == "PUT /dev/builds/item-1/ack")
        #expect(write(planner.plan(.unfollow, payload: payload(.issueUpdated)))?.route == "DELETE /dev/issues/item-1")
        let reply = write(planner.plan(.reply, payload: payload(.handoffNeedsYou), text: "  Oui, vas-y \n"))
        #expect(reply?.route == "POST /handoffs/item-1/reply")
        #expect(body(reply)["text"] as? String == "Oui, vas-y")
        guard case .nothing = planner.plan(.reply, payload: payload(.handoffNeedsYou), text: "   ") else {
            Issue.record("an empty reply sends nothing")
            return
        }
    }

    /// "Répondre" on a chat reply writes in the chat; a card of actions only opens, since each
    /// line is read before it runs and the push carries neither the numbers nor the revs.
    @Test func chatButtons() {
        #expect(NotificationCategory.chatReply.actions == [.reply, .open])
        #expect(NotificationCategory.chatProposal.actions == [.open])
        #expect(NotificationCategory.chatProposal.feature == .chat)
        #expect(payload(.chatProposal, nil).openURL?.absoluteString == "hub://chat")
        let reply = write(planner.plan(.reply, payload: payload(.chatReply, nil), text: " Oui, ce soir \n"))
        #expect(reply?.route == "POST /chat/messages")
        #expect(body(reply)["text"] as? String == "Oui, ce soir")
        #expect(reply?.descriptor.idempotencyKey != nil)
        guard case .nothing = planner.plan(.reply, payload: payload(.chatReply, nil), text: "  ") else {
            Issue.record("an empty reply sends nothing")
            return
        }
        guard case .open(let url) = planner.plan(.open, payload: payload(.chatProposal, nil)) else {
            Issue.record("a card of actions opens the chat")
            return
        }
        #expect(url?.absoluteString == "hub://chat")
    }

    @Test func reminderButtons() {
        #expect(write(planner.plan(.done, payload: payload(.reminderDue)))?.route == "POST /reminders/item-1/done")
        #expect(body(write(planner.plan(.doneForToday, payload: payload(.reminderDue))))["stop"] as? Bool == false)
        let hour = write(planner.plan(.inAnHour, payload: payload(.reminderDue)))
        #expect(hour?.route == "POST /reminders/item-1/snooze")
        #expect(body(hour)["on"] as? String == "2026-11-26 16:31")
        #expect(body(write(planner.plan(.tomorrow, payload: payload(.reminderDue))))["on"] as? String == "2026-11-27")
    }

    @Test func tomorrowKeepsTheReminderTime() throws {
        let reminders = try Fixtures.decode(RemindersResponse.self, from: "reminders").reminders
        let timed = try #require(reminders.first { $0.onMoment?.time != nil })
        let plan = planner.plan(.tomorrow, payload: payload(.reminderDue, timed.id), reminder: timed)
        let expected = "2026-11-27 \(timed.onMoment!.time!.description)"
        #expect(body(write(plan))["on"] as? String == expected)
    }

    @Test func anHourLaterCrossesMidnight() {
        let late = NotificationActionPlanner(now: now.addingTimeInterval(8 * 3600), timeZone: paris)
        #expect(late.inAnHour.description == "2026-11-27 00:31")
    }

    /// "Envoyer à la session" only opens the item with its message: the send stays a tap in the
    /// app, and the button is there only where the hub offers `dev_to_session`.
    @Test func sendToSessionOpensTheItemAndFollowsTheHub() {
        guard case .sendToSession(let url) = planner.plan(.sendToSession, payload: payload(.runFailed, "b_91c2e07a")) else {
            Issue.record("send to the session opens the app on the item")
            return
        }
        #expect(url?.absoluteString == "hub://run/b_91c2e07a")
        #expect(NotificationAction.sendToSession.opensApp && NotificationAction.sendToSession.needsUnlock)
        #expect(NotificationAction.sendToSession.title == "Envoyer à la session")
        let older: (HubFeature) -> Bool = { $0 != .devToSession }
        #expect(NotificationCategory.prAttention.actions(offering: older) == [.open, .acknowledge, .acknowledgeUntilTomorrow])
        #expect(NotificationCategory.prComment.actions(offering: older) == [.open, .markRead])
        #expect(NotificationCategory.runFailed.actions(offering: { _ in true }).last == .sendToSession)
        #expect(NotificationCategory.runFailed.actions(offering: { $0 != .dev }).isEmpty)
    }

    @Test func openingTimerAndMismatchedButtons() {
        guard case .merge(let url) = planner.plan(.merge, payload: payload(.prReady, url: "hub://pr/a")) else {
            Issue.record("merge opens the app on the merge dialog")
            return
        }
        #expect(url?.absoluteString == "hub://pr/a")
        guard case .open(let opened) = planner.plan(.open, payload: payload(.prReady, url: "hub://pr/a")) else {
            Issue.record("open opens the app")
            return
        }
        #expect(opened?.absoluteString == "hub://pr/a")
        guard case .timer(.addMinute, let key) = planner.plan(.addMinute, payload: nil, timerKey: "pasta") else {
            Issue.record("+1 min goes to the timer engine")
            return
        }
        #expect(key == "pasta")
        guard case .nothing = planner.plan(.stopTimer, payload: nil),
            case .nothing = planner.plan(.done, payload: payload(.prAttention)),
            case .nothing = planner.plan(.acknowledge, payload: payload(.prAttention, nil))
        else {
            Issue.record("a button that does not fit sends nothing")
            return
        }
    }

    @Test func everyBackgroundButtonHasItsIntent() {
        for category in NotificationCategory.allCases {
            guard let kind = PushKind(rawValue: category.rawValue.replacingOccurrences(of: ".repeating", with: "")) else { continue }
            for action in category.actions where !action.opensApp {
                let item = payload(kind)
                let planned = planner.plan(action, payload: item, text: "ok")
                let intent = NotificationIntents.intent(for: action, payload: item, title: "", text: "ok")
                #expect((write(planned) != nil) == (intent != nil), "\(category) \(action)")
            }
        }
    }
}

@Suite("Silent pushes and the Notification Center")
struct NotificationSweepTests {
    @Test func aSilentPushNamesTheListsToFetchOnce() throws {
        let userInfo: [AnyHashable: Any] = [
            "aps": ["content-available": 1], "hub": ["changed": ["dev", "kb", "bogus", "dev", "reminders"], "cleared": ["n_1"]],
        ]
        let refresh = try #require(SilentRefresh(userInfo: userInfo))
        #expect(refresh.lists == [.dev, .knowledge, .reminders])
        #expect(refresh.cleared == ["n_1"])
        #expect(
            Set(RefreshedList.allCases.map(\.rawValue))
                == ["dev", "reminders", "handoffs", "tasks", "sessions", "guides", "logs", "meals", "kb", "features"])
        #expect(PushKind.runFailed.refreshedList == .dev && PushKind.handoffNeedsYou.refreshedList == .handoffs)
        #expect(PushKind.mealEstimated.refreshedList == nil)
    }

    private let delivered = [
        DeliveredNotification(identifier: "a", userInfo: ["hub": ["n": "n_1", "kind": "pr.attention", "id": "widgets-412", "space": "pro"]]),
        DeliveredNotification(identifier: "b", userInfo: ["hub": ["n": "n_2", "kind": "reminder.due", "id": "appeler", "space": "perso"]]),
        DeliveredNotification(identifier: "c", userInfo: ["other": "app"]),
        DeliveredNotification(identifier: "d", userInfo: ["hub": ["n": "n_3", "kind": "pr.comment", "id": "widgets-412", "space": "pro"]]),
    ]

    @Test func clearedRemovesByNotificationID() {
        #expect(NotificationSweep.cleared(["n_1", "n_9"], in: delivered) == ["a"])
        #expect(NotificationSweep.cleared([], in: delivered).isEmpty)
    }

    @Test func anOpenedItemRemovesEveryNotificationAboutIt() {
        let shown: Set<URL> = [URL(string: "hub://pr/widgets-412")!]
        #expect(NotificationSweep.opening(shown, in: delivered) == ["a", "d"])
    }
}

@Suite("Notification actions against the mock")
struct NotificationActionRunTests {
    private func repository(_ scenario: MockOptions.Scenario = .standard) -> Repository {
        let stores = HubStores(location: .temporary(), keychain: KeychainStore(storage: MemorySecretStorage()))
        let client = MockHubClient(options: MockOptions(scenario: scenario, clock: .fixed(Fixtures.now)))
        return Repository(client: client, stores: stores)
    }

    @Test func aButtonIsSentOrQueuedWhenOffline() async throws {
        let item = payload(.reminderDue, "2026-11-20-appeler-le-comptable")
        let plan = NotificationActionPlanner().plan(.done, payload: item, title: "Appeler le comptable")
        let write = try #require(write(plan))

        let online = repository()
        #expect(try await write.run(on: online) == false)

        let offline = repository(.offline)
        #expect(try await write.run(on: offline) == true)
        let queued = await offline.stores.outbox.pending
        #expect(queued.first?.label == "Fait · Appeler le comptable")
    }

    @Test func aWorkPushGetsItsItemFromTheServer() async throws {
        let work = PushPayload(notificationID: "n_255f3a9d4c26a78096a8ce5b", kind: .prAttention, space: .pro)
        guard case .nothing = NotificationActionPlanner().plan(.acknowledge, payload: work),
            case .open(nil) = NotificationActionPlanner().plan(.open, payload: work)
        else {
            Issue.record("an id-less payload names no item")
            return
        }
        let client = MockHubClient(options: MockOptions(clock: .fixed(Fixtures.now)))
        let resolved = try await work.resolved(using: client)
        #expect(resolved.notificationID == "n_255f3a9d4c26a78096a8ce5b")
        #expect(resolved.id == "shop-api-77-4dfef293")
        #expect(resolved.openURL?.absoluteString == "hub://pr/shop-api-77-4dfef293")
        #expect(write(NotificationActionPlanner().plan(.acknowledge, payload: resolved))?.route == "PUT /dev/prs/shop-api-77-4dfef293/ack")

        let known = payload(.prAttention, "widgets-412")
        #expect(try await known.resolved(using: client) == known)
        let gone = PushPayload(notificationID: "x", kind: .prAttention, space: .pro)
        await #expect(throws: APIError.self) { try await gone.resolved(using: client) }
    }

    @Test func aRefusalThrows() async throws {
        let plan = NotificationActionPlanner().plan(.done, payload: payload(.reminderDue, "nope"))
        let write = try #require(write(plan))
        await #expect(throws: APIError.self) { try await write.run(on: repository()) }
    }
}
