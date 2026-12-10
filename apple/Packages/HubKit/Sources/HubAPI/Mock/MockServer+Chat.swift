import CryptoKit
import Foundation
import HubCore
import HubFixtures

// The chat of docs/hub-api.md §20, as the mock serves it: the fixtures' conversation, turns
// that answer a moment later with a canned reply, the proposals card approved or declined by
// number and rev, choices answered once. No event stream: the app polls the mock.

struct MockChat: Sendable {
    struct OpenTurn: Sendable {
        var turn: ChatTurn
        var text: String
        var hasFiles: Bool
        var hasVoice: Bool
        /// Wall time: the fixed clock of previews never moves, the answer still comes.
        var sent: Date
    }

    var messages: [ChatMessage] = []
    var proposals: [ChatProposal] = []
    var turns: [String: ChatTurn] = [:]
    var open: [OpenTurn] = []
    var files: [String: (data: Data, mimetype: String)] = [:]
    var answerSeconds: TimeInterval = 2.5

    var nextSeq: Int { (messages.map(\.seq).max() ?? 0) + 1 }
}

extension MockDatabase {
    mutating func seedChat(load: (String) -> Data?) {
        func decode<T: Decodable>(_ name: String, as type: T.Type) -> T? {
            load(name).flatMap { try? HubJSON.decoder().decode(type, from: $0) }
        }
        chat.messages = decode("chat-messages", as: ChatMessagesPage.self)?.messages ?? []
        chat.proposals = decode("chat-proposals", as: ChatProposalsResponse.self)?.proposals ?? []
        let parked = clock.now.addingTimeInterval(-3 * 3600)
        chat.proposals.append(
            ChatProposal(
                thread: "whatsapp", number: 1, rev: "5a0d7c2e9f41",
                summary: words("Envoyer à Jo : « J’arrive vers 19 h, je prends le pain »"), tool: "send_message",
                kind: .write, read: .none, message: nil, createdAt: parked,
                expiresAt: parked.addingTimeInterval(14 * 86_400)))
        seedQuestionFromWhatsApp()
    }

    /// A question the assistant asked in WhatsApp, shown in the app's thread too: a tap here answers it.
    mutating func seedQuestionFromWhatsApp() {
        let question = words("Mardi ou jeudi pour le plombier\u{202F}?")
        let asked = clock.now.addingTimeInterval(-2 * 3600)
        chat.messages.append(
            ChatMessage(
                id: "m_7c1e5a9d3b20", seq: chat.nextSeq, role: .assistant, kind: .choice, text: question,
                createdAt: asked,
                choice: ChatChoice(
                    id: "c_4e8a1f6b2d90", question: question, options: [words("Mardi"), words("Jeudi")],
                    thread: "whatsapp"),
                read: .none))
    }

    /// Moves the open turns on: running at once, answered after `answerSeconds`.
    mutating func finishChatTurns() {
        let wall = Date()
        var still: [MockChat.OpenTurn] = []
        for var entry in chat.open {
            if entry.turn.status == .queued {
                entry.turn.status = .running
                entry.turn.startedAt = clock.now
                chat.turns[entry.turn.id] = entry.turn
                appendChat(role: .assistant, kind: .progress, text: chatProgress(for: entry), turn: entry.turn.id)
            }
            guard wall.timeIntervalSince(entry.sent) >= chat.answerSeconds else {
                still.append(entry)
                continue
            }
            if entry.hasVoice, let index = chat.messages.firstIndex(where: { $0.id == entry.turn.message }) {
                chat.messages[index].transcript = words(Self.demoTranscript)
            }
            let reply: ChatMessage
            if entry.hasVoice, let note = Self.demoVoiceReply {
                reply = appendChat(
                    role: .assistant, kind: .voice, text: "", files: [note], transcript: chatReply(for: entry),
                    turn: entry.turn.id)
            } else {
                reply = appendChat(role: .assistant, kind: .text, text: chatReply(for: entry), turn: entry.turn.id)
            }
            entry.turn.status = .done
            entry.turn.reply = reply.id
            entry.turn.finishedAt = clock.now
            chat.turns[entry.turn.id] = entry.turn
        }
        chat.open = still
    }

    @discardableResult
    mutating func appendChat(
        role: ChatRole, kind: ChatMessageKind, text: String, files: [ChatFile] = [], transcript: String? = nil,
        turn: String? = nil, replyTo: String? = nil, mark: ChatMark? = nil, device: String? = nil
    ) -> ChatMessage {
        let message = ChatMessage(
            id: "m_\(nextHex(12))", seq: chat.nextSeq, role: role, kind: kind, text: text, files: files,
            transcript: transcript, createdAt: clock.now, turn: turn, device: device, replyTo: replyTo, mark: mark)
        chat.messages.append(message)
        if chat.messages.count > 2000 { chat.messages.removeFirst(chat.messages.count - 2000) }
        return message
    }

    static let demoTranscript = "(Démo) Ton message vocal, tel que le serveur l’aurait compris."

    /// The fixtures' spoken reply, answered again to a voice message.
    static var demoVoiceReply: ChatFile? {
        let sha = "303809e0ff979f9b6a0e862d075b5026e971fbc6946b68c57df0775dc7e9f5da"
        guard let data = try? Fixtures.chatFile(sha) else { return nil }
        return ChatFile(name: "reponse.ogg", mimetype: "audio/ogg", size: data.count, sha256: sha)
    }

    func chatProgress(for entry: MockChat.OpenTurn) -> String {
        if entry.hasVoice { return words("J’écoute ton message vocal") }
        return words(entry.hasFiles ? "Je regarde ce que tu m’as envoyé" : "Je réfléchis")
    }

    func chatReply(for entry: MockChat.OpenTurn) -> String {
        if entry.hasVoice {
            return words("J’ai bien entendu ton message. En démo, je réponds avec des exemples : appaire ton hub pour me parler pour de vrai.")
        }
        if entry.hasFiles {
            return words("J’ai bien reçu ton fichier. En démo, je ne le lis pas : appaire ton hub et je m’en occupe.")
        }
        return words("C’est noté. En démo, je réponds avec des exemples : appaire ton hub pour me parler pour de vrai.")
    }
}

extension MockServer {
    /// How long a turn takes to answer, for tests that do not want to wait.
    public func setChatAnswerDelay(_ seconds: TimeInterval) {
        db.chat.answerSeconds = seconds
    }

    func chatRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, Self.shape(parts, words: ["messages", "turns", "cancel", "proposals", "approve", "decline", "choices", "files", "events"])) {
        case ("GET", ""):
            return .json(chatOverview())

        case ("GET", "messages"):
            let limit = min(100, max(1, Int(request.value("limit") ?? "") ?? 50))
            var list = db.chat.messages
            if let after = request.value("after").flatMap(Int.init) {
                list = Array(list.filter { $0.seq > after }.prefix(limit))
                return .json(ChatMessagesPage(messages: list, before: nil))
            }
            if let before = request.value("before").flatMap(Int.init) { list = list.filter { $0.seq < before } }
            let page = Array(list.suffix(limit))
            let more = list.count > page.count
            return .json(ChatMessagesPage(messages: page, before: more ? page.first?.seq : nil))

        case ("POST", "messages"):
            return try sendChat(request)

        case ("GET", "turns/*"):
            guard let turn = db.chat.turns[parts[1]] else { throw .notFound }
            return .json(ChatTurnResponse(turn: turn))

        case ("POST", "turns/*/cancel"):
            guard var turn = db.chat.turns[parts[1]] else { throw .notFound }
            if !turn.status.isOver {
                turn.status = .cancelled
                turn.finishedAt = db.clock.now
                db.chat.turns[turn.id] = turn
                db.chat.open.removeAll { $0.turn.id == turn.id }
                db.appendChat(role: .assistant, kind: .notice, text: db.words("Réponse annulée."), turn: turn.id)
            }
            return .json(ChatTurnResponse(turn: turn))

        case ("GET", "proposals"):
            let thread = request.value("thread") ?? ChatThread.lineup
            let list = thread == "all" ? db.chat.proposals : db.chat.proposals.filter { $0.thread == thread }
            return .json(ChatProposalsResponse(proposals: list))

        case ("POST", "proposals/approve"):
            return try answerProposals(request, approve: true)

        case ("POST", "proposals/decline"):
            return try answerProposals(request, approve: false)

        case ("POST", "choices/*"):
            return try answerChoice(parts[1], request)

        case ("GET", "files/*"):
            let sha = parts[1]
            if let kept = db.chat.files[sha] { return MockResponse(status: 200, body: kept.data, contentType: kept.mimetype) }
            let named = db.chat.messages.lazy.flatMap(\.files).first { $0.sha256 == sha }
            guard let named, let data = (try? Fixtures.chatFile(sha)) ?? (try? Fixtures.mealPhoto("\(sha).jpg")) else {
                throw .notFound
            }
            return MockResponse(status: 200, body: data, contentType: named.mimetype)

        default:
            throw .notFound
        }
    }

    private func chatOverview() -> ChatOverview {
        let open = db.chat.open.first
        let progress = open.flatMap { entry in
            db.chat.messages.last { $0.turn == entry.turn.id && $0.kind == .progress }?.text
        }
        func pending(_ thread: String) -> Int { db.chat.proposals.filter { $0.thread == thread }.count }
        let lineup = ChatThread(
            id: ChatThread.lineup, label: "Lineup", working: open != nil, turn: open?.turn.id,
            since: open?.turn.createdAt, progress: progress, pending: pending(ChatThread.lineup),
            voice: ChatVoice(transcription: true, replies: true, maxSeconds: 300))
        let whatsapp = ChatThread(id: "whatsapp", label: "WhatsApp", pending: pending("whatsapp"))
        return ChatOverview(thread: lineup, threads: [lineup, whatsapp])
    }

    private func sendChat(_ request: MockRequest) throws(APIError) -> MockResponse {
        let body = try request.decode(ChatMessageIn.self)
        let text = body.text.filter { !$0.unicodeScalars.allSatisfy { $0.properties.generalCategory == .format } }
        let uploads = body.files ?? []
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !uploads.isEmpty else {
            throw .invalid(field: "text", detail: "Send text, files or both.")
        }
        guard text.count <= ChatMessageIn.textLimit else {
            throw .invalid(field: "text", detail: "text is at most \(ChatMessageIn.textLimit) characters.")
        }
        guard uploads.count <= ChatUpload.maxCount else { throw .invalid(field: "files", detail: "4 files at most.") }
        let voice = uploads.contains { $0.mimetype.lowercased().hasPrefix("audio/") }
        if voice, uploads.count > 1 || !text.isEmpty {
            throw .invalid(field: "files", detail: "A voice message goes alone, with no text.")
        }
        guard uploads.allSatisfy({ $0.data.count <= ChatUpload.maxBytes }),
            uploads.reduce(0, { $0 + $1.data.count }) <= ChatUpload.maxTotalBytes
        else { throw .tooLarge }
        guard db.chat.open.count < 5 else { throw .rateLimited(retryAfter: .seconds(30)) }

        var files: [ChatFile] = []
        for upload in uploads {
            let sha = Self.sha256(upload.data)
            db.chat.files[sha] = (upload.data, upload.mimetype)
            files.append(ChatFile(name: upload.name, mimetype: upload.mimetype, size: upload.data.count, sha256: sha))
        }
        let turnID = "t_\(db.nextHex(12))"
        let message = db.appendChat(
            role: .user, kind: voice ? .voice : .text, text: text, files: files, turn: turnID, replyTo: body.replyTo,
            device: "d_mock")
        let turn = ChatTurn(id: turnID, status: .queued, message: message.id, createdAt: db.clock.now)
        db.chat.turns[turnID] = turn
        db.chat.open.append(MockChat.OpenTurn(turn: turn, text: text, hasFiles: !files.isEmpty, hasVoice: voice, sent: Date()))
        return .json(ChatSent(message: message, turn: turn), status: 202)
    }

    private func answerProposals(_ request: MockRequest, approve: Bool) throws(APIError) -> MockResponse {
        let selection = try request.decode(ChatProposalSelection.self)
        guard !selection.items.isEmpty else { throw .invalid(field: "items", detail: "Name at least one action.") }
        let waiting = db.chat.proposals.filter { $0.thread == selection.thread }
        let chosen = selection.items.compactMap { item in waiting.first { $0.number == item.number && $0.rev == item.rev } }
        guard chosen.count == selection.items.count, Set(selection.items.map(\.number)).count == chosen.count else {
            throw .server(status: 409, code: "proposal_changed", detail: "These actions changed: choose again.")
        }
        // Each email is its own tap: a go naming two runs nothing.
        if approve, chosen.filter(\.sendsEmail).count > 1 {
            throw .invalid(field: "items", detail: "One email per tap: approve each email on its own.")
        }
        // An email goes only when the go names the digest of the card the app drew.
        if approve {
            for (item, proposal) in zip(selection.items, chosen) where proposal.sendsEmail {
                guard let digest = proposal.email?.digest, item.email == digest else {
                    throw .server(status: 409, code: "card_unseen", detail: "This email was not shown whole: nothing was sent.")
                }
            }
        }
        db.chat.proposals.removeAll { proposal in chosen.contains { $0.id == proposal.id } }

        var outcome = ChatOutcome(thread: selection.thread)
        var held: [Int: MockMailSend.Held] = [:]
        if approve {
            for proposal in chosen {
                guard proposal.sendsEmail else {
                    outcome.done.append(ChatOutcome.Done(number: proposal.number, summary: proposal.summary))
                    continue
                }
                switch db.holdSend(proposal) {
                case .success(let hold):
                    held[proposal.number] = hold
                    outcome.done.append(ChatOutcome.Done(number: proposal.number, summary: proposal.summary, note: db.heldNote))
                case .failure(let refusal):
                    outcome.failed.append(ChatOutcome.Failed(number: proposal.number, summary: proposal.summary, error: refusal.text))
                }
            }
        } else {
            outcome.declined = chosen.map(\.number)
        }
        guard selection.thread == ChatThread.lineup else { return .json(ChatOutcomeResponse(outcome: outcome)) }

        let numbers = Set(chosen.map(\.number))
        let failed = Dictionary(outcome.failed.map { ($0.number, $0.error) }, uniquingKeysWith: { $1 })
        var cardID: String?
        for index in db.chat.messages.indices where db.chat.messages[index].kind == .proposals {
            var card = db.chat.messages[index]
            guard card.items.contains(where: { numbers.contains($0.number) && $0.status == .pending }) else { continue }
            for item in card.items.indices where numbers.contains(card.items[item].number) {
                let number = card.items[item].number
                if let hold = held[number] {
                    card.items[item].status = .running
                    card.items[item].note = db.heldNote
                    card.items[item].hold = hold.id
                    card.items[item].undoUntil = hold.until
                } else if let error = failed[number] {
                    card.items[item].status = .failed
                    card.items[item].note = error
                } else {
                    card.items[item].status = approve ? .done : .declined
                }
            }
            if card.items.allSatisfy(\.status.isFinal) { card.mark = .done }
            db.chat.messages[index] = card
            cardID = card.id
        }
        let text: String
        if approve, !held.isEmpty, chosen.count == 1 {
            text = db.words("Envoi programmé : %@.", chosen[0].summary)
        } else if approve {
            text = chosen.count == 1 ? db.words("Fait : %@.", chosen[0].summary) : db.words("Fait : %@ actions.", "\(chosen.count)")
        } else {
            text = chosen.count == 1 ? db.words("Refusé : %@.", chosen[0].summary) : db.words("Refusé : %@ actions.", "\(chosen.count)")
        }
        let mark: ChatMark? = approve && held.isEmpty && failed.isEmpty ? .done : (failed.isEmpty ? nil : .failed)
        outcome.message = db.appendChat(role: .assistant, kind: .result, text: text, replyTo: cardID, mark: mark)
        return .json(ChatOutcomeResponse(outcome: outcome))
    }

    private func answerChoice(_ id: String, _ request: MockRequest) throws(APIError) -> MockResponse {
        guard let index = db.chat.messages.firstIndex(where: { $0.choice?.id == id }), var choice = db.chat.messages[index].choice else {
            throw .notFound
        }
        guard choice.answered == nil else { throw .server(status: 409, code: "answered", detail: "This question is answered.") }
        let answer = try request.decode(ChatChoiceAnswer.self)
        guard !answer.selected.isEmpty, answer.selected.allSatisfy(choice.options.contains),
            choice.multiple || answer.selected.count == 1
        else { throw .invalid(field: "selected", detail: "Pick among the options.") }
        choice.answered = answer.selected
        db.chat.messages[index].choice = choice
        let turnID = "t_\(db.nextHex(12))"
        let message = db.appendChat(
            role: .user, kind: .text, text: answer.selected.joined(separator: ", "), turn: turnID,
            replyTo: db.chat.messages[index].id, device: "d_mock")
        let turn = ChatTurn(id: turnID, status: .queued, message: message.id, createdAt: db.clock.now)
        db.chat.turns[turnID] = turn
        db.chat.open.append(MockChat.OpenTurn(turn: turn, text: message.text, hasFiles: false, hasVoice: false, sent: Date()))
        return .json(ChatChoiceResponse(turn: turn), status: 202)
    }

    static func sha256(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }
}
