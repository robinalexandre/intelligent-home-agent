import Foundation
import HubCore

// Sending emails as the mock hub answers it: an email waiting on its own card, sent on its tap
// after a few seconds held (wall time, so the countdown runs whatever the mock's clock), the
// cancel of a held send, the mailboxes' switches and the sends.

struct MockMailSend: Sendable {
    struct Held: Sendable {
        var id: String
        var card: String?
        var number: Int
        /// Wall time: the fixed clock of tests and screenshots never moves, the send still goes.
        var until: Date
        var send: MailSend
    }

    var accounts = MailSendAccounts()
    var activity = MailSendActivity()
    var held: [Held] = []
    /// Holds over, by id: `true` once sent, `false` once cancelled.
    var settled: [String: Bool] = [:]
}

extension MockDatabase {
    /// The demo's email: a reply drafted for the user, waiting on its own card for their tap.
    mutating func seedEmailToSend() {
        let asked = clock.now.addingTimeInterval(-20 * 60)
        let answered = asked.addingTimeInterval(40)
        let turn = "t_5a8c2e0b7d14"
        let email = ChatEmail(
            account: "iCloud", from: "Sam Lee <sam@example.com>", to: ["max@example.com"], cc: ["kim@example.com", "lea@example.com"],
            bcc: ["sam.lee@example.org"], recipients: 4, subject: words("Commande 1042 à la librairie"),
            preview: words(
                """
                Bonjour Max,

                Le total de la commande 1042 s’élève à 120,50 €. Je te joins le reçu de la librairie.

                Peux-tu me dire quand je peux passer la récupérer ? Je suis libre jeudi après-midi et samedi matin.

                Bonne journée,
                Sam
                """),
            attachments: [ChatEmailAttachment(name: "recu-1042.pdf", type: "application/pdf", size: 48_213)],
            digest: "9b1f0c7e3a5d2846e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f7")
        let summary = words("Envoyer le brouillon « Commande 1042 à la librairie » à Max Carter (iCloud)")
        let request = ChatMessage(
            id: "m_6d2f9a0c4e18", seq: chat.nextSeq, role: .user, text: words("Réponds à Max pour la commande 1042, avec le reçu."),
            createdAt: asked, turn: turn, device: "d_3f2a9c81", read: .none)
        chat.messages.append(request)
        let reply = ChatMessage(
            id: "m_b3e70d5a9c21", seq: chat.nextSeq, role: .assistant,
            text: words("J’ai préparé la réponse à Max dans tes brouillons, avec le reçu. Relis-la : elle part seulement quand tu touches **Envoyer**."),
            createdAt: answered, turn: turn, mark: .done, read: .others)
        chat.messages.append(reply)
        let item = ChatItem(number: 4, rev: "c81e4f2a90b7", summary: summary, read: .others, status: .pending, email: email)
        let card = ChatMessage(
            id: "m_f0a4c6e2b819", seq: chat.nextSeq, role: .assistant, kind: .proposals, text: words("1 action attend ton accord."),
            createdAt: answered, turn: turn, mark: .waiting, items: [item], read: .others)
        chat.messages.append(card)
        chat.proposals.append(
            ChatProposal(
                number: 4, rev: item.rev, summary: summary, tool: ChatProposal.sendEmailTool, kind: .write, read: .others,
                message: card.id, createdAt: answered, expiresAt: answered.addingTimeInterval(14 * 86_400), email: email))
    }

    /// Holds an approved email for its seconds to cancel; refused when its mailbox may not send.
    mutating func holdSend(_ proposal: ChatProposal) -> Result<MockMailSend.Held, MockSendRefusal> {
        let email = proposal.email
        let account = mailSend.accounts.accounts.first { $0.name == email?.account }
        guard let account, account.canSend, account.send else {
            return .failure(MockSendRefusal(text: words("L’envoi est coupé pour cette boîte : rien n’a été envoyé.")))
        }
        let send = MailSend(
            id: "s_\(nextHex(10))", at: clock.now, account: account.name, from: email?.from ?? account.address, to: email?.to ?? [],
            cc: email?.cc ?? [], bcc: email?.bcc ?? [], subject: email?.subject ?? proposal.summary,
            attachments: email?.attachments.map(\.name) ?? [], status: .held)
        let held = MockMailSend.Held(
            id: "h_\(nextHex(12))", card: proposal.message, number: proposal.number,
            until: Date().addingTimeInterval(TimeInterval(mailSend.accounts.undoSeconds)), send: send)
        mailSend.held.append(held)
        return .success(held)
    }

    /// The note the card's item carries while its send is held.
    var heldNote: String { words("Envoi dans %@ s : tu peux encore annuler.", "\(mailSend.accounts.undoSeconds)") }

    /// Sends what is held once its seconds are over.
    mutating func finishHeldSends() {
        let now = Date()
        for held in mailSend.held where held.until <= now { settle(held, sent: true) }
    }

    /// A held send goes, or is cancelled: its card's item says so, the activity keeps it.
    mutating func settle(_ held: MockMailSend.Held, sent: Bool) {
        mailSend.held.removeAll { $0.id == held.id }
        mailSend.settled[held.id] = sent
        var send = held.send
        send.at = clock.now
        send.status = sent ? .sent : .cancelled
        send.sentCopy = sent ? .saved : nil
        send.draft = sent ? .inTrash : .kept
        mailSend.activity.sends.insert(send, at: 0)
        guard let index = chat.messages.firstIndex(where: { $0.id == held.card }),
            let item = chat.messages[index].items.firstIndex(where: { $0.number == held.number })
        else { return }
        var card = chat.messages[index]
        card.items[item].status = sent ? .done : .failed
        card.items[item].note = words(sent ? "Envoyé." : "Annulé : rien n’a été envoyé.")
        card.items[item].hold = nil
        card.items[item].undoUntil = nil
        if card.items.allSatisfy(\.status.isFinal) { card.mark = .done }
        chat.messages[index] = card
    }
}

struct MockSendRefusal: Error, Sendable {
    var text: String
}

extension MockServer {
    /// Tests only: how long a send stays held after its tap.
    public func setSendUndoSeconds(_ seconds: Int) {
        db.mailSend.accounts.undoSeconds = seconds
    }

    func mailSendRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, Self.shape(parts, words: ["mail", "send", "accounts", "activity", "holds", "cancel"])) {
        case ("GET", "mail/send/accounts"):
            return .json(db.mailSend.accounts)

        case ("PUT", "mail/send/accounts/*"):
            guard let index = db.mailSend.accounts.accounts.firstIndex(where: { $0.name == parts[3] }) else { throw .notFound }
            let body = try request.decode([String: JSONValue].self)
            guard case .bool(let on) = body["send"] else { throw .invalid(field: "send", detail: "send must be true or false.") }
            let account = db.mailSend.accounts.accounts[index]
            guard account.canSend || !on else {
                throw .server(status: 409, code: "cannot_send", detail: account.why ?? "This mailbox cannot send.")
            }
            db.mailSend.accounts.accounts[index].send = on
            // Off cancels every send of the mailbox still held.
            if !on {
                for held in db.mailSend.held where held.send.account == account.name { db.settle(held, sent: false) }
            }
            return .json(MailSendAccountResponse(account: db.mailSend.accounts.accounts[index]))

        case ("GET", "mail/send/activity"):
            return .json(db.mailSend.activity)

        case ("POST", "mail/send/holds/*/cancel"):
            let id = parts[3]
            if let sent = db.mailSend.settled[id] {
                guard !sent else { throw .server(status: 409, code: "too_late", detail: "This email is already sent.") }
                return .json(MailSendHoldResponse(hold: MailSendHold(id: id, state: .cancelled)))
            }
            guard let held = db.mailSend.held.first(where: { $0.id == id }) else { throw .notFound }
            db.settle(held, sent: false)
            return .json(MailSendHoldResponse(hold: MailSendHold(id: id, state: .cancelled)))

        default:
            throw .notFound
        }
    }
}
