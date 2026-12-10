import AVFoundation
import AppIntents
import Foundation
import HubAPI
import HubCore
import HubDesign
import HubIntents
import HubStore
import Observation

/// The chat with the assistant (DESIGN §7.13, API §20): the `lineup` thread, kept live while it
/// is on screen through the event stream, or by polling a client that cannot stream (the mock,
/// the demo). The proposals card is answered only by an explicit tap, by number and rev.
@Observable @MainActor
final class ChatStore {
    /// A file picked in the composer, not sent yet.
    struct Attachment: Identifiable, Hashable, Sendable {
        let id = UUID()
        var name: String
        var mimetype: String
        var data: Data

        var isImage: Bool { mimetype.hasPrefix("image/") }
        var isAudio: Bool { mimetype.hasPrefix("audio/") }
    }

    /// A message of the user's that the hub has not kept yet.
    struct Outgoing: Identifiable, Hashable, Sendable {
        let id: UUID
        var text: String
        var attachments: [Attachment]
        var failed: APIError?
        let key: String
        var replyTo: String?
    }

    enum Live: Equatable, Sendable {
        case off
        case streaming
        case polling
    }

    enum Answer: Sendable {
        case sent
        case changed
        case failed(APIError)
    }

    private(set) var messages: [ChatMessage] = []
    private(set) var overview: ChatOverview?
    private(set) var state = ChatState(working: false)
    private(set) var outgoing: [Outgoing] = []
    private(set) var loadError: APIError?
    private(set) var isLoaded = false
    private(set) var olderCursor: Int?
    private(set) var isLoadingOlder = false
    private(set) var live: Live = .off
    /// Cards whose answer is on its way: their buttons wait.
    private(set) var answering: Set<String> = []
    /// Choices answered on this device, shown answered before the hub says so.
    private(set) var picked: [String: [String]] = [:]
    /// Counts what the views turn into haptics (DESIGN §13.2).
    private(set) var arrivals = 0
    private(set) var approvals = 0
    private(set) var failures = 0
    /// The message the next one answers: quoted above the composer, named in what is sent.
    private(set) var replying: ChatMessage?

    private let repository: Repository
    @ObservationIgnored private var liveTask: Task<Void, Never>?
    @ObservationIgnored private var viewers = 0
    @ObservationIgnored private var audio: [String: Data] = [:]

    init(repository: Repository) {
        self.repository = repository
    }

    private var client: any HubClientProtocol { repository.client }

    var lastSeq: Int? { messages.last?.seq }

    var voice: ChatVoice? { overview?.thread.voice }

    /// The other chats with actions waiting for the user's go (WhatsApp, Telegram).
    var othersWaiting: [ChatThread] { overview?.othersWaiting ?? [] }

    /// Whether the hub has said, with its own `404`, that the chat is off.
    var isOff: Bool { loadError == .notFound }

    /// The messages to draw: progress lines fold once their turn has its reply.
    var shown: [ChatMessage] {
        let answered = Set(messages.compactMap { $0.kind == .text || $0.kind == .voice ? ($0.role == .assistant ? $0.turn : nil) : nil })
        return messages.filter { message in
            guard message.kind == .progress, let turn = message.turn else { return true }
            return !answered.contains(turn)
        }
    }

    // MARK: Reading

    /// The cached page first, then the hub's latest; then the thread stays live while a view
    /// shows it (`open()` / `close()`).
    func load() async {
        if messages.isEmpty, let cached = await repository.cached(.chat, as: ChatMessagesPage.self) {
            merge(cached.value.messages)
            olderCursor = cached.value.before
        }
        do {
            let page = try await repository.fetch(.chat, Routes.Chat.messages())
            merge(page.value.messages)
            if olderCursor == nil || messages.first?.seq == page.value.messages.first?.seq { olderCursor = page.value.before }
            loadError = nil
        } catch {
            loadError = error
        }
        isLoaded = true
        await refreshOverview()
    }

    func refreshOverview() async {
        guard let value = try? await client.send(Routes.Chat.overview()) else { return }
        overview = value
        if live != .streaming { state = ChatState(value.thread) }
    }

    func loadOlder() async {
        guard let cursor = olderCursor, !isLoadingOlder else { return }
        isLoadingOlder = true
        defer { isLoadingOlder = false }
        guard let page = try? await client.send(Routes.Chat.messages(before: cursor)) else { return }
        merge(page.messages)
        olderCursor = page.before
    }

    /// A view shows the thread: it goes live (and the hub stops pushing, API §20.7).
    func open() {
        viewers += 1
        guard liveTask == nil else { return }
        liveTask = Task { [weak self] in await self?.runLive() }
    }

    func close() {
        viewers = max(0, viewers - 1)
        guard viewers == 0 else { return }
        liveTask?.cancel()
        liveTask = nil
        live = .off
    }

    private func runLive() async {
        var backoff: Duration = .seconds(1)
        while !Task.isCancelled {
            do throws(APIError) {
                let lines = try await client.lines(Routes.Chat.events(after: lastSeq), lastEventID: nil)
                live = .streaming
                backoff = .seconds(1)
                var parser = ServerSentEventParser()
                do {
                    for try await line in lines {
                        guard let event = parser.feed(line), let chat = ChatEvent(name: event.name, data: Data(event.data.utf8)) else { continue }
                        apply(chat)
                    }
                } catch {}
                if Task.isCancelled { return }
            } catch {
                if error == .streamUnsupported {
                    await poll()
                    return
                }
                if error == .notFound {
                    loadError = .notFound
                    live = .off
                    return
                }
                live = .polling
                await pollOnce()
                try? await Task.sleep(for: backoff)
                backoff = min(backoff * 2, .seconds(30))
            }
        }
    }

    /// Without a stream: every 2 s while the assistant works or a message is on its way, every
    /// 15 s otherwise.
    private func poll() async {
        live = .polling
        while !Task.isCancelled {
            await pollOnce()
            let busy = state.working || !outgoing.filter({ $0.failed == nil }).isEmpty || hasSendsUnderWay
            try? await Task.sleep(for: busy ? .seconds(2) : .seconds(15))
        }
    }

    private func pollOnce() async {
        // The latest page, not only what came after: a card's items and a transcript change in place.
        if let page = try? await client.send(Routes.Chat.messages()) { merge(page.messages) }
        await refreshOverview()
    }

    /// Wakes a polling loop at once after a write.
    private func nudge() {
        guard live == .polling else { return }
        Task { await pollOnce() }
    }

    func apply(_ event: ChatEvent) {
        switch event {
        case .message(let message), .messageChanged(let message):
            merge([message])
        case .turn(let turn):
            if turn.status.isOver, state.turn == turn.id { state = ChatState(working: false) }
        case .state(let value):
            state = value
        case .proposals(let thread, let list):
            guard var value = overview else { return }
            for index in value.threads.indices where value.threads[index].id == thread {
                value.threads[index].pending = list.count
            }
            if value.thread.id == thread { value.thread.pending = list.count }
            overview = value
        }
    }

    private func merge(_ incoming: [ChatMessage]) {
        guard !incoming.isEmpty else { return }
        var byID = Dictionary(messages.map { ($0.id, $0) }, uniquingKeysWith: { $1 })
        var added = false
        for message in incoming {
            if byID[message.id] == nil, message.role == .assistant { added = true }
            byID[message.id] = message
        }
        messages = byID.values.sorted { $0.seq < $1.seq }
        for message in incoming {
            if let choice = message.choice, choice.answered != nil { picked[choice.id] = nil }
        }
        if added { arrivals += 1 }
    }

    // MARK: Writing

    /// Sends the user's words and files. Never through the outbox: a message that cannot go
    /// stays on screen with "Réessayer".
    @discardableResult
    func send(text: String, attachments: [Attachment]) async -> Bool {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty || !attachments.isEmpty else { return false }
        let entry = Outgoing(
            id: UUID(), text: trimmed, attachments: attachments, key: UUID().uuidString.lowercased(), replyTo: replying?.id)
        replying = nil
        outgoing.append(entry)
        return await deliver(entry)
    }

    func reply(to message: ChatMessage) { replying = message }

    func cancelReply() { replying = nil }

    /// The message a reply points at, when it is in what is loaded.
    func quoted(by message: ChatMessage) -> ChatMessage? {
        guard let id = message.replyTo else { return nil }
        return messages.first { $0.id == id }
    }

    func retry(_ id: UUID) async {
        guard let index = outgoing.firstIndex(where: { $0.id == id }) else { return }
        outgoing[index].failed = nil
        await deliver(outgoing[index])
    }

    func discard(_ id: UUID) {
        outgoing.removeAll { $0.id == id }
    }

    @discardableResult
    private func deliver(_ entry: Outgoing) async -> Bool {
        let uploads = entry.attachments.map { ChatUpload(name: $0.name, mimetype: $0.mimetype, data: $0.data) }
        do {
            let sent = try await client.send(Routes.Chat.send(ChatMessageIn(text: entry.text, files: uploads, replyTo: entry.replyTo), idempotencyKey: entry.key))
            outgoing.removeAll { $0.id == entry.id }
            for attachment in entry.attachments where attachment.isAudio {
                if let file = sent.message.audio { audio[file.sha256] = attachment.data }
            }
            merge([sent.message])
            state = ChatState(working: true, turn: sent.turn.id, since: sent.turn.createdAt, progress: state.progress)
            nudge()
            // Siri and Spotlight learn the habit, never the words: the intent goes without them.
            Task.detached(priority: .background) { _ = try? await AskAssistantIntent().donate() }
            return true
        } catch {
            if let index = outgoing.firstIndex(where: { $0.id == entry.id }) { outgoing[index].failed = error }
            failures += 1
            return false
        }
    }

    func cancelTurn() async {
        guard let turn = state.turn else { return }
        _ = try? await client.send(Routes.Chat.cancel(turn: turn))
        state = ChatState(working: false)
        nudge()
    }

    /// Approves the items picked on a card: all or nothing, by number and rev.
    func approve(_ items: [ChatItem], on card: ChatMessage) async -> Answer {
        await answer(items, on: card, approve: true)
    }

    func decline(_ items: [ChatItem], on card: ChatMessage) async -> Answer {
        await answer(items, on: card, approve: false)
    }

    private func answer(_ items: [ChatItem], on card: ChatMessage, approve: Bool) async -> Answer {
        let waiting = items.filter { $0.status == .pending }
        guard !waiting.isEmpty, !answering.contains(card.id) else { return .changed }
        // An email this app could not draw is never approved from here, only declined.
        if approve, waiting.contains(where: { $0.sendsEmail && $0.email == nil }) {
            return .failed(.server(status: 409, code: "card_unseen", detail: ""))
        }
        answering.insert(card.id)
        defer { answering.remove(card.id) }
        let selection = ChatProposalSelection(cardItems: waiting)
        let numbers = Set(waiting.map(\.number))
        do {
            let endpoint = approve ? Routes.Chat.approve(selection) : Routes.Chat.decline(selection)
            let outcome = try await client.send(endpoint).outcome
            updateCard(card.id, numbers: numbers, outcome: outcome, approved: approve)
            if let message = outcome.message { merge([message]) }
            if approve { approvals += 1 }
            nudge()
            return .sent
        } catch {
            failures += 1
            if case .server(409, "proposal_changed"?, _) = error {
                await pollOnce()
                return .changed
            }
            return .failed(error)
        }
    }

    private func updateCard(_ id: String, numbers: Set<Int>, outcome: ChatOutcome, approved: Bool) {
        guard let index = messages.firstIndex(where: { $0.id == id }) else { return }
        var card = messages[index]
        let failed = Set(outcome.failed.map(\.number))
        for item in card.items.indices where numbers.contains(card.items[item].number) {
            let number = card.items[item].number
            card.items[item].status = !approved ? .declined : failed.contains(number) ? .failed : .done
            if let error = outcome.failed.first(where: { $0.number == number })?.error { card.items[item].note = error }
            // An email approved is held a few seconds before it goes: running until the hub says.
            if approved, card.items[item].sendsEmail, let done = outcome.done.first(where: { $0.number == number }) {
                card.items[item].status = .running
                card.items[item].note = done.note
                card.items[item].hold = done.hold ?? card.items[item].hold
                card.items[item].undoUntil = done.undoUntil ?? card.items[item].undoUntil
            }
        }
        if card.items.allSatisfy(\.status.isFinal) { card.mark = .done }
        messages[index] = card
    }

    // MARK: Sending emails

    enum CancelAnswer: Sendable {
        case cancelled
        /// The seconds were over: the email went.
        case tooLate
        case failed(APIError)
    }

    /// Sends cancelled from this device, by card and number: said as cancelled, never as failed.
    private(set) var cancelledSends: Set<String> = []

    static func sendKey(card: String, number: Int) -> String { "\(card)#\(number)" }

    /// An email held after its tap: nothing goes out.
    func cancelSend(_ item: ChatItem, on card: ChatMessage) async -> CancelAnswer {
        guard let hold = item.hold else { return .tooLate }
        let key = Self.sendKey(card: card.id, number: item.number)
        guard !answering.contains(key) else { return .cancelled }
        answering.insert(key)
        defer { answering.remove(key) }
        do {
            _ = try await client.send(Routes.MailSend.cancel(hold: hold))
            cancelledSends.insert(key)
            if let index = messages.firstIndex(where: { $0.id == card.id }),
                let position = messages[index].items.firstIndex(where: { $0.number == item.number })
            {
                var updated = messages[index]
                updated.items[position].status = .failed
                updated.items[position].note = nil
                updated.items[position].hold = nil
                updated.items[position].undoUntil = nil
                if updated.items.allSatisfy(\.status.isFinal) { updated.mark = .done }
                messages[index] = updated
            }
            nudge()
            return .cancelled
        } catch {
            nudge()
            if case .server(409, "too_late"?, _) = error { return .tooLate }
            failures += 1
            return .failed(error)
        }
    }

    /// Something of the thread moves by itself soon: an email held, or on its way.
    var hasSendsUnderWay: Bool {
        messages.contains { message in message.items.contains(where: \.isSending) }
    }

    /// What waits in another chat (WhatsApp, Telegram), answered from the app.
    func proposals(in thread: String) async throws(APIError) -> [ChatProposal] {
        try await client.send(Routes.Chat.proposals(thread: thread)).proposals
    }

    func answer(_ proposals: [ChatProposal], approve: Bool) async -> Result<ChatOutcome, APIError> {
        guard !proposals.isEmpty else { return .failure(.invalid(field: "items", detail: "")) }
        if approve, proposals.contains(where: { $0.sendsEmail && $0.email == nil }) {
            return .failure(.server(status: 409, code: "card_unseen", detail: ""))
        }
        do {
            let selection = ChatProposalSelection(proposals)
            let outcome = try await client.send(approve ? Routes.Chat.approve(selection) : Routes.Chat.decline(selection)).outcome
            if approve { approvals += 1 }
            await refreshOverview()
            return .success(outcome)
        } catch {
            failures += 1
            return .failure(error)
        }
    }

    func choose(_ choice: ChatChoice, _ selected: [String]) async -> Answer {
        guard !selected.isEmpty, choice.answered == nil, picked[choice.id] == nil else { return .changed }
        picked[choice.id] = selected
        do {
            let answer = try await client.send(Routes.Chat.choose(choice.id, selected: selected))
            if let turn = answer.turn {
                state = ChatState(working: true, turn: turn.id, since: turn.createdAt, progress: nil)
            }
            nudge()
            return .sent
        } catch {
            picked[choice.id] = nil
            failures += 1
            if case .server(409, "answered"?, _) = error {
                await pollOnce()
                return .changed
            }
            return .failed(error)
        }
    }

    // MARK: Files

    /// A voice note's waveform and length, read once.
    struct NoteInfo: Hashable, Sendable {
        var levels: [Float]
        var duration: TimeInterval
    }

    private(set) var notes: [String: NoteInfo] = [:]

    // MARK: Links

    /// The sites opened from this thread since the app started.
    private(set) var openedHosts: Set<String> = []

    /// The sites the user sent (in their messages and voice notes) or opened here: a link to
    /// one of them does not ask first, whatever the reply read (`LinkCheck`).
    var knownHosts: Set<String> {
        var hosts = openedHosts
        for message in messages where message.isFromUser {
            hosts.formUnion(LinkCheck.userHosts(in: message.text))
            if let transcript = message.transcript { hosts.formUnion(LinkCheck.userHosts(in: transcript)) }
        }
        return hosts
    }

    func checkLink(_ url: URL, text: String?, in message: ChatMessage) -> LinkCheck.Verdict {
        LinkCheck.check(url.absoluteString, text: text, read: message.read, known: knownHosts)
    }

    func opened(_ host: String?) {
        if let host { openedHosts.insert(LinkCheck.normalized(host)) }
    }

    func prepareNote(_ file: ChatFile) async {
        guard notes[file.sha256] == nil, let data = try? await audioData(for: file) else { return }
        let levels = await WaveformSampler.levels(of: data, count: 40)
        let duration = (try? AVAudioPlayer(data: data))?.duration ?? 0
        notes[file.sha256] = NoteInfo(levels: levels, duration: duration)
    }

    /// A voice note's bytes, fetched once per run of the app.
    func audioData(for file: ChatFile) async throws(APIError) -> Data {
        if let kept = audio[file.sha256] { return kept }
        let data = try await client.send(Routes.Chat.file(file.sha256))
        audio[file.sha256] = data
        return data
    }

    func fileData(for file: ChatFile) async throws(APIError) -> Data {
        try await client.send(Routes.Chat.file(file.sha256))
    }

    /// After an unpairing: nothing of the conversation stays in memory.
    func forget() {
        close()
        messages = []
        overview = nil
        outgoing = []
        audio = [:]
        notes = [:]
        openedHosts = []
        picked = [:]
        isLoaded = false
        olderCursor = nil
    }
}
