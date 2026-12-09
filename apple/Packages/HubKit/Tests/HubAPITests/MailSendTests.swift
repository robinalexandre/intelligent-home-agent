import Foundation
import HubCore
import HubFixtures
import Testing

@testable import HubAPI

@Suite("Sending emails")
struct MailSendTests {
    // MARK: Reading what the hub says

    private static let item = #"""
        {"number": 4, "rev": "c81e4f2a90b7", "summary": "Send the draft", "read": "others", "status": "pending", "note": null,
         "email": {"account": "Home", "from": "Sam <sam@example.com>", "to": ["max@example.com"],
                   "cc": ["kim@example.com"], "bcc": [], "recipients": 2, "subject": "Order 1042 at the bookshop",
                   "preview": "Hello Max,\n\nThe total comes to 120.50.\n\nSam",
                   "attachments": [{"name": "receipt.pdf", "type": "application/pdf", "size": 48213}],
                   "digest": "9b1f0c7e3a5d2846e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f7", "later": {"x": 1}},
         "hold": "h_0123456789ab", "undo_until": "2026-12-09T10:00:10Z"}
        """#

    @Test("A card item reads its email, its hold and until when it can be cancelled")
    func cardItem() throws {
        let item = try HubJSON.decode(ChatItem.self, from: Data(Self.item.utf8))
        let email = try #require(item.email)
        #expect(item.sendsEmail)
        #expect(email.account == "Home" && email.to == ["max@example.com"] && email.cc == ["kim@example.com"])
        #expect(email.recipients == 2 && email.recipientCount == 2)
        let counted = ChatEmail(from: "Sam", to: ["a@x.org", "A@x.org"], cc: ["b@x.org"], bcc: ["c@x.org"], subject: "s")
        #expect(counted.recipientCount == 3)
        #expect(email.preview.contains("\n\nThe total"))
        #expect(email.attachments == [ChatEmailAttachment(name: "receipt.pdf", type: "application/pdf", size: 48213)])
        #expect(email.digest == Self.digest)
        #expect(item.hold == "h_0123456789ab")
        let until = try #require(item.undoUntil)
        #expect(until == Instant.parse("2026-12-09T10:00:10Z"))
        #expect(item.isHeld(at: until.addingTimeInterval(-3)))
        #expect(!item.isHeld(at: until))
    }

    private static let digest = "9b1f0c7e3a5d2846e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f7"

    @Test("An email this build cannot draw whole is left out, so it can only be declined; the item still asks for its own tap")
    func malformedEmail() throws {
        let file = #"{"name": "a.pdf", "type": "application/pdf", "size": 3}"#
        let whole: [String: String] = [
            "account": #""Home""#, "from": #""Sam <sam@example.com>""#, "to": #"["a@b.org"]"#,
            "cc": #"["kim@b.org"]"#, "bcc": "[]", "recipients": "2", "subject": #""x""#,
            "preview": #""Hello""#, "attachments": "[\(file)]", "digest": #""\#(Self.digest)""#,
        ]
        func email(_ changes: [String: String?]) -> String {
            var fields = whole
            for (key, value) in changes { fields[key] = value }
            return "{" + fields.sorted { $0.key < $1.key }.map { #""\#($0.key)": \#($0.value)"# }.joined(separator: ", ") + "}"
        }
        let drawn = try HubJSON.decode(ChatItem.self, from: Data(#"{"number": 1, "rev": "r", "summary": "s", "status": "pending", "email": \#(email([:]))}"#.utf8))
        #expect(drawn.email?.cc == ["kim@b.org"])
        #expect(try HubJSON.decode(ChatEmail.self, from: Data(email(["recipients": nil]).utf8)).recipientCount == 2)
        var cases = [#""a string""#, #"[1, 2]"#, email(["to": "[]", "cc": "[]", "bcc": "[]"])]
        // Every field the digest covers, missing or of another shape: shown empty, it would be
        // approved unseen (a malformed cc must not read as no cc).
        for key in ["account", "from", "to", "cc", "bcc", "subject", "preview", "attachments", "digest"] {
            cases.append(email([key: nil]))
            cases.append(email([key: "7"]))
        }
        cases += [
            email(["cc": #"["kim@b.org", 4]"#]), email(["cc": "null"]), email(["recipients": #""2""#]),
            // A digest that is not 64 lowercase hex digits.
            email(["digest": #""abc""#]), email(["digest": #""\#(Self.digest.uppercased())""#]), email(["digest": #""\#(Self.digest)0""#]),
            // A file it cannot read whole would be a file sent unseen.
            email(["attachments": #"[\#(file), {"size": 3}]"#]), email(["attachments": #"[{"name": 4}]"#]),
            email(["attachments": #"[{"name": "a.pdf"}]"#]), email(["attachments": #"[{"name": "a.pdf", "type": "x", "size": -1}]"#]),
            email(["attachments": #""a.pdf""#]),
        ]
        for email in cases {
            let json = #"{"number": 1, "rev": "r", "summary": "s", "status": "pending", "email": \#(email), "hold": 7, "undo_until": "soon"}"#
            let item = try HubJSON.decode(ChatItem.self, from: Data(json.utf8))
            #expect(item.email == nil, "\(email)")
            #expect(item.sendsEmail, "\(email)")
            #expect(item.hold == nil && item.undoUntil == nil)
            #expect(item.summary == "s" && item.status == .pending)
        }
    }

    @Test("An older hub's item, or a null email, is an action like any other")
    func olderItem() throws {
        let older = try HubJSON.decode(ChatItem.self, from: Data(#"{"number": 1, "rev": "r", "summary": "s", "status": "pending"}"#.utf8))
        #expect(older.email == nil && !older.sendsEmail && older.hold == nil)
        let nulled = try HubJSON.decode(ChatItem.self, from: Data(#"{"number": 1, "rev": "r", "summary": "s", "status": "pending", "email": null}"#.utf8))
        #expect(!nulled.sendsEmail)
    }

    @Test("A proposal of send_email_draft sends an email, even with no preview")
    func proposals() throws {
        let page = try Fixtures.decode(ChatProposalsResponse.self, from: "chat-proposals-email")
        let proposal = try #require(page.proposals.first)
        #expect(proposal.sendsEmail && proposal.email?.subject == "Commande 1042 à la librairie")
        #expect(proposal.item.sendsEmail && proposal.item.email == proposal.email && proposal.item.hold == "h_3e9a0c1d5b72")
        let bare = #"{"number": 9, "rev": "r", "tool": "send_email_draft", "created_at": "2026-12-09T10:00:00Z", "expires_at": "2026-12-23T10:00:00Z"}"#
        #expect(try HubJSON.decode(ChatProposal.self, from: Data(bare.utf8)).sendsEmail)
        let older = try Fixtures.decode(ChatProposalsResponse.self, from: "chat-proposals")
        #expect(older.proposals.allSatisfy { !$0.sendsEmail && $0.email == nil })
    }

    @Test("The mailboxes and the sends read leniently: an unknown value is neutral, a broken entry skipped")
    func accountsAndActivity() throws {
        let accounts = try Fixtures.decode(MailSendAccounts.self, from: "mail-send-accounts")
        #expect(accounts.perHour == 10 && accounts.undoSeconds == 10)
        #expect(accounts.sending.map(\.name) == ["iCloud"])
        #expect(accounts.accounts.last?.canSend == false && accounts.accounts.last?.why?.isEmpty == false)

        let body = #"{"days": 30, "sends": [{"id": "s_1", "subject": "x", "status": "bounced", "sent_copy": "elsewhere", "draft": "gone"}, {"subject": "no id"}]}"#
        let activity = try HubJSON.decode(MailSendActivity.self, from: Data(body.utf8))
        #expect(activity.sends.count == 1)
        #expect(activity.sends[0].status == .unknown && activity.sends[0].sentCopy == .unknown && activity.sends[0].draft == .unknown)
        let empty = try HubJSON.decode(MailSendAccounts.self, from: Data("{}".utf8))
        #expect(empty.accounts.isEmpty && empty.undoSeconds == 10)
    }

    // MARK: Feature detection

    @Test("A hub that does not list mail_send has no sending; the accounts list names the feature")
    func featureDetection() throws {
        let older = Data(#"{"assistant_name": "Sam", "features": ["chat", "mail_automations"], "api_level": 3}"#.utf8)
        let about = try HubJSON.decode(HubAbout.self, from: older)
        #expect(about.features?.contains(HubFeature.mailSend.rawValue) == false)
        let newer = Data(#"{"assistant_name": "Sam", "features": ["chat", "mail_send"]}"#.utf8)
        #expect(try HubJSON.decode(HubAbout.self, from: newer).features?.compactMap(HubFeature.init(rawValue:)) == [.chat, .mailSend])
        #expect(HubFeature(rootPath: "/mail/send/accounts") == .mailSend)
        #expect(HubFeature(rootPath: "/mail/send/activity") == nil)
    }

    @Test("A hub without sending answers 404 on the accounts: the feature is marked not served")
    func featureOff() async throws {
        let mock = MockHubClient(options: MockOptions(failures: [MockFailure("GET /mail/send/accounts", .notFound)]))
        let seen = FeatureEvents()
        let client = FeatureWatchingClient(mock) { feature, served in await seen.add(feature, served) }
        await #expect(throws: APIError.notFound) { _ = try await client.send(Routes.MailSend.accounts()) }
        #expect(await seen.events == [FeatureEvents.Event(feature: .mailSend, served: false)])
    }

    // MARK: Routes

    @Test("Routes: a mailbox's name is one segment, the cancel carries an empty body")
    func routes() {
        #expect(Routes.MailSend.accounts().path == "/mail/send/accounts")
        let put = Routes.MailSend.setSend("Home Box/2", true)
        #expect(put.method == .put && put.path == "/mail/send/accounts/Home%20Box%2F2")
        #expect(bodyObject(put.body)["send"] as? Bool == true)
        #expect(Routes.MailSend.activity().path == "/mail/send/activity")
        let cancel = Routes.MailSend.cancel(hold: "h_0123456789ab")
        #expect(cancel.method == .post && cancel.path == "/mail/send/holds/h_0123456789ab/cancel")
        #expect(bodyObject(cancel.body).isEmpty && cancel.body != nil)
    }

    @Test("The go on an email names its card's digest; a decline and any other action never do")
    func approveNamesTheCard() throws {
        let drawn = try HubJSON.decode(
            ChatEmail.self,
            from: Data(
                #"{"account": "Home", "from": "Sam", "to": ["a@b"], "cc": [], "bcc": [], "subject": "x", "preview": "", "attachments": [], "digest": "\#(Self.digest)"}"#
                    .utf8))
        #expect(drawn.attachments.isEmpty && drawn.digest == Self.digest)
        let email = ChatItem(number: 4, rev: "r4", summary: "Send", status: .pending, email: drawn)
        let plain = ChatItem(number: 5, rev: "r5", summary: "File", status: .pending)
        let unshown = ChatItem(number: 6, rev: "r6", summary: "Send", status: .pending, sendsEmail: true)

        func items(_ endpoint: Endpoint<ChatOutcomeResponse>) -> [[String: Any]] {
            bodyObject(endpoint.body)["items"] as? [[String: Any]] ?? []
        }
        let approve = items(Routes.Chat.approve(ChatProposalSelection(cardItems: [email])))
        #expect(approve.count == 1 && approve[0]["email"] as? String == Self.digest && approve[0]["rev"] as? String == "r4")
        let decline = items(Routes.Chat.decline(ChatProposalSelection(cardItems: [email, plain])))
        #expect(decline.count == 2 && decline.allSatisfy { $0["email"] == nil && $0.count == 2 })
        let others = items(Routes.Chat.approve(ChatProposalSelection(cardItems: [plain, unshown])))
        #expect(others.count == 2 && others.allSatisfy { $0["email"] == nil && $0.count == 2 })
    }

    @Test("A go on an email without its card's digest, or with another, sends nothing: 409 card_unseen")
    func cardUnseen() async throws {
        let mock = fixedMock()
        let email = try #require(try await mock.send(Routes.Chat.proposals()).proposals.first { $0.sendsEmail })
        let unseen = APIError.server(status: 409, code: "card_unseen", detail: "This email was not shown whole: nothing was sent.")
        for digest in [nil, String(repeating: "0", count: 64)] {
            let selection = ChatProposalSelection(thread: email.thread, items: [.init(number: email.number, rev: email.rev, email: digest)])
            await #expect(throws: unseen) { _ = try await mock.send(Routes.Chat.approve(selection)) }
        }
        #expect(try await mock.send(Routes.Chat.proposals()).proposals.contains { $0.id == email.id })
        #expect(await mock.server.recordedHolds.isEmpty)
        let declined = try await mock.send(Routes.Chat.decline(ChatProposalSelection([email]))).outcome
        #expect(declined.declined == [email.number])
    }

    // MARK: The mock

    @Test("The demo's email waits on its own card; a go naming two emails runs nothing")
    func demoCard() async throws {
        let mock = fixedMock()
        let card = try #require(try await mock.send(Routes.Chat.messages()).messages.last { $0.kind == .proposals })
        let item = try #require(card.items.first)
        #expect(card.items.count == 1 && item.sendsEmail && item.email?.attachments.count == 1 && item.status == .pending)
        let email = try #require(try await mock.send(Routes.Chat.proposals()).proposals.first { $0.sendsEmail })
        var other = email
        other.number = 5
        other.rev = "5e0f1a2b3c4d"
        await mock.server.edit { [other] db in db.chat.proposals.append(other) }
        await #expect(throws: APIError.invalid(field: "items", detail: "One email per tap: approve each email on its own.")) {
            _ = try await mock.send(Routes.Chat.approve(ChatProposalSelection([email, other])))
        }
        #expect(try await mock.send(Routes.Chat.proposals()).proposals.filter(\.sendsEmail).count == 2)
    }

    @Test("Send holds the email; cancel in time sends nothing and says so; the activity keeps it")
    func sendThenCancel() async throws {
        let mock = fixedMock()
        let email = try #require(try await mock.send(Routes.Chat.proposals()).proposals.first { $0.sendsEmail })
        let outcome = try await mock.send(Routes.Chat.approve(ChatProposalSelection([email]))).outcome
        #expect(outcome.done.map(\.number) == [email.number] && outcome.done.first?.note?.isEmpty == false)

        let held = try #require(try await heldItem(mock, number: email.number))
        #expect(held.status == .running && held.isHeld(at: Date()))
        let hold = try #require(held.hold)
        let cancelled = try await mock.send(Routes.MailSend.cancel(hold: hold)).hold
        #expect(cancelled == MailSendHold(id: hold, state: .cancelled))
        let after = try #require(try await heldItem(mock, number: email.number))
        #expect(after.hold == nil && after.undoUntil == nil && after.status == .failed && after.note?.isEmpty == false)
        #expect(try await mock.send(Routes.MailSend.activity()).sends.first?.status == .cancelled)
        await #expect(throws: APIError.notFound) { _ = try await mock.send(Routes.MailSend.cancel(hold: "h_000000000000")) }
    }

    @Test("Once its seconds are over the email is sent: the card says so and cancel is too late")
    func sendGoes() async throws {
        let mock = fixedMock()
        await mock.server.setSendUndoSeconds(0)
        let email = try #require(try await mock.send(Routes.Chat.proposals()).proposals.first { $0.sendsEmail })
        _ = try await mock.send(Routes.Chat.approve(ChatProposalSelection([email])))
        let card = try #require(try await mock.send(Routes.Chat.messages()).messages.first { $0.items.contains { $0.number == email.number } })
        let item = try #require(card.items.first { $0.number == email.number })
        #expect(item.status == .done && item.hold == nil && card.mark == .done)
        let sends = try await mock.send(Routes.MailSend.activity()).sends
        #expect(sends.first?.status == .sent && sends.first?.subject == email.email?.subject && sends.first?.sentCopy == .saved)
        let holds = await mock.server.recordedHolds
        let hold = try #require(holds.first)
        await #expect(throws: APIError.server(status: 409, code: "too_late", detail: "This email is already sent.")) {
            _ = try await mock.send(Routes.MailSend.cancel(hold: hold))
        }
    }

    @Test("A mailbox's switch: on, off, and refused where it cannot send")
    func switches() async throws {
        let mock = fixedMock()
        let page = try await mock.send(Routes.MailSend.accounts())
        #expect(page.accounts.map(\.name) == ["iCloud", "Gmail", "Travail"])
        let on = try await mock.send(Routes.MailSend.setSend("Gmail", true)).account
        #expect(on.send)
        #expect(try await mock.send(Routes.MailSend.accounts()).sending.map(\.name) == ["iCloud", "Gmail"])
        await #expect(throws: APIError.server(status: 409, code: "cannot_send", detail: page.accounts[2].why)) {
            _ = try await mock.send(Routes.MailSend.setSend("Travail", true))
        }
        await #expect(throws: APIError.notFound) { _ = try await mock.send(Routes.MailSend.setSend("Nope", true)) }
    }

    @Test("With its mailbox's switch off, the go fails the email and sends nothing")
    func switchedOff() async throws {
        let mock = fixedMock()
        _ = try await mock.send(Routes.MailSend.setSend("iCloud", false))
        let email = try #require(try await mock.send(Routes.Chat.proposals()).proposals.first { $0.sendsEmail })
        let outcome = try await mock.send(Routes.Chat.approve(ChatProposalSelection([email]))).outcome
        #expect(outcome.done.isEmpty && outcome.failed.map(\.number) == [email.number])
        #expect(try await mock.send(Routes.MailSend.activity()).sends.first?.status != .held)
    }

    @Test("Turning a mailbox off cancels its held sends; their cancel still answers")
    func switchOffCancelsHeld() async throws {
        let mock = fixedMock()
        let email = try #require(try await mock.send(Routes.Chat.proposals()).proposals.first { $0.sendsEmail })
        _ = try await mock.send(Routes.Chat.approve(ChatProposalSelection([email])))
        let hold = try #require(try await heldItem(mock, number: email.number)?.hold)
        _ = try await mock.send(Routes.MailSend.setSend("iCloud", false))
        let after = try #require(try await heldItem(mock, number: email.number))
        #expect(after.hold == nil && after.status == .failed)
        #expect(try await mock.send(Routes.MailSend.cancel(hold: hold)).hold.state == .cancelled)
    }

    private func heldItem(_ mock: MockHubClient, number: Int) async throws -> ChatItem? {
        try await mock.send(Routes.Chat.messages()).messages.lazy.flatMap(\.items).first { $0.number == number && $0.sendsEmail }
    }
}

extension MockServer {
    /// Every hold made or settled, for tests.
    var recordedHolds: [String] { db.mailSend.held.map(\.id) + db.mailSend.settled.keys.sorted() }
}
