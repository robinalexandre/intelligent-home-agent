import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI
import UniformTypeIdentifiers

/// A session read like a document (DESIGN §6.7): header, then prompts, replies, tools and markers
/// in a 680 pt column, loaded by pages around where it opens. "Sommaire", ⌘F find, chevrons
/// between prompts, and the session's actions.
struct TranscriptScreen: View {
    let target: TranscriptTarget
    @Environment(SessionsStore.self) private var store

    var body: some View {
        TranscriptContent(target: target, seedFrom: store)
    }
}

private struct TranscriptContent: View {
    let target: TranscriptTarget

    @Environment(SessionsStore.self) private var store
    @Environment(SessionsRemoteStore.self) private var remote
    @Environment(Router.self) private var router
    @Environment(ToastCenter.self) private var toasts
    @Environment(\.openTranscript) private var openTranscript
    @Environment(\.agentBack) private var agentBack
    @Environment(\.closeTranscript) private var closeTranscript
    @Environment(\.sessionsRequests) private var requests
    @Environment(\.sessionsHostsActions) private var hostsActions
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @State private var model: TranscriptModel
    @State private var scrolledID: Int?
    @State private var showsOutline = SessionsLaunch.outline
    @State private var showsFind: Bool
    @State private var showsInfo = SessionsLaunch.info
    @State private var pushedAgent: TranscriptTarget?
    @State private var measured = MeasuredWidth()
    @State private var isScrolling = false
    @State private var chevronsAwake = false
    @State private var restCount = 0
    @State private var pin = ReadingPin()
    @State private var focusFindOnAppear = false
    @State private var nearEnd = true
    /// The last message index the reader has seen: later ones are unread while they are up.
    @State private var seenTail: Int?
    @FocusState private var findFocused: Bool
    @Environment(\.accessibilityVoiceOverEnabled) private var voiceOver
    @Environment(\.accessibilitySwitchControlEnabled) private var switchControl

    private let ages = RelativeAge()
    static let headerID = -1
    static let footerID = -2

    /// What this transcript showed last time in this run comes back on the first frame, at the
    /// message that was at the top; else the anchor is in view.
    init(target: TranscriptTarget, seedFrom store: SessionsStore) {
        self.target = target
        let model = TranscriptModel(target: target)
        model.seed(from: store)
        if let find = SessionsLaunch.find { model.findText = find }
        _model = State(initialValue: model)
        _scrolledID = State(initialValue: model.restoredPosition ?? model.highlighted)
        _showsFind = State(initialValue: SessionsLaunch.find != nil)
    }

    private var detail: SessionDetail? { store.detail(target.sessionID).value }
    private var session: SessionSummary? { store.summary(target.sessionID) }

    private var agent: SessionAgent? {
        guard target.isAgent else { return nil }
        return detail?.agents.first { $0.stream == target.stream }
    }

    var body: some View {
        content
            .navigationTitle(barTitle)
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar { toolbar }
            .safeAreaInset(edge: .top, spacing: 0) {
                if showsFind {
                    TranscriptFindBar(model: model, focused: $findFocused, jump: jump(to:), close: closeFind)
                        .transition(.move(edge: .top).combined(with: .opacity))
                        .onAppear {
                            guard focusFindOnAppear else { return }
                            focusFindOnAppear = false
                            Task { findFocused = true }
                        }
                }
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                if !target.isAgent, let session, remote.isAvailable {
                    SessionRemotePanel(session: session) { await refreshTranscript() }
                }
            }
            .inspectorSheet(isPresented: $showsOutline) {
                TranscriptOutline(
                    entries: outline, current: currentPrompt,
                    select: { index in
                        Task { await reveal(index) }
                        #if os(iOS)
                        showsOutline = false
                        #endif
                    })
            }
            .navigationDestination(item: $pushedAgent) { TranscriptScreen(target: $0) }
            .onAppear { pin.pin(scrolledID, at: .now) }
            .task { await load() }
            .onChange(of: scrolledID) { old, id in
                if let back = pin.reported(id, previous: old, at: .now) {
                    scrolledID = back
                } else if let id, id >= 0 {
                    store.keep(position: id, for: target)
                }
            }
            .onChange(of: requests.find) { _, _ in openFind() }
            .onChange(of: requests.refresh) { _, _ in Task { await refreshTranscript() } }
            .modifier(TranscriptSectionActions(
                isPublished: !hostsActions, find: { openFind() }, refresh: { await refreshTranscript() }))
            .menuBarActions(\.itemActions, itemActions)
    }

    // MARK: Content

    @ViewBuilder
    private var content: some View {
        switch model.phase {
        case .failed(let error) where model.messages.isEmpty:
            failure(error)
        case .loading where model.messages.isEmpty:
            ScrollView {
                VStack(alignment: .leading, spacing: Spacing.xl) {
                    header
                    ForEach(0..<5, id: \.self) { SkeletonRow(seed: $0).shimmering() }
                }
                .readingColumn()
            }
            .accessibilityLabel(Text(CommonCopy.preparing))
        default:
            transcript
        }
    }

    private var transcript: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    header
                        .padding(.bottom, Spacing.xl)
                        .id(Self.headerID)
                    if model.hasEarlier { edge(.top) }
                    ForEach(Array(model.messages.enumerated()), id: \.element.index) { position, message in
                        block(message, previous: position > 0 ? model.messages[position - 1] : nil)
                            .id(message.index)
                    }
                    if model.hasLater { edge(.bottom) }
                    Color.clear.frame(height: Spacing.jumbo + Spacing.xxl)
                        .id(Self.footerID)
                }
                .scrollTargetLayout()
                .readingColumn()
            }
            .scrollPosition(id: $scrolledID, anchor: .top)
            .onScrollPhaseChange { _, phase in
                if phase == .interacting { pin.release() }
                isScrolling = phase.isScrolling
                if phase.isScrolling {
                    withAnimation(HubMotion.adapted(.easeOut(duration: 0.2), reduceMotion: reduceMotion)) { chevronsAwake = true }
                } else {
                    restCount += 1
                }
            }
            .onScrollGeometryChange(for: Bool.self) { geometry in
                ScrollEnd(geometry).isReached
            } action: { _, end in
                nearEnd = end
            }
            .onChange(of: atEnd, initial: true) { _, end in
                if end { seenTail = tail }
            }
            .onChange(of: model.total) { _, _ in
                if atEnd { seenTail = tail }
            }
            .task(id: restCount) {
                guard restCount > 0 else { return }
                do { try await Task.sleep(for: .seconds(1.5)) } catch { return }
                guard !isScrolling else { return }
                withAnimation(HubMotion.adapted(.easeOut(duration: 0.4), reduceMotion: reduceMotion)) { chevronsAwake = false }
            }
            .measuresWidth($measured)
            .onChange(of: measured.value) { old, new in
                if old > 0, old != new, let back = pin.relayout(showing: scrolledID, at: .now) {
                    scrolledID = back
                }
            }
            .overlay(alignment: .bottomTrailing) { endControls(proxy) }
        }
        .background(Color.hubBackground)
    }

    /// Whether the reader sees the newest message: the window reaches the stream's end and the
    /// view is at its bottom.
    private var atEnd: Bool { nearEnd && !model.hasLater }
    private var tail: Int { model.total - 1 }

    /// Messages that arrived since the reader last saw the end.
    private var unread: Int {
        guard !atEnd, let seenTail else { return 0 }
        return max(0, tail - seenTail)
    }

    /// The jump to the newest message stands above the prompt chevrons, in the same corner.
    private func endControls(_ proxy: ScrollViewProxy) -> some View {
        VStack(alignment: .trailing, spacing: 0) {
            if !atEnd {
                JumpToBottomButton(unread: unread) { jumpToEnd(proxy) }
                    .padding(Spacing.l)
                    .transition(.scale.combined(with: .opacity))
            }
            promptChevrons
        }
        .animation(HubMotion.spring, value: atEnd)
    }

    /// Loads the stream's last page when it is not in the window, then scrolls to its end.
    private func jumpToEnd(_ proxy: ScrollViewProxy) {
        Task {
            if model.hasLater { _ = await model.reveal(tail, using: store) }
            withAnimation(HubMotion.adapted(HubMotion.spring, reduceMotion: reduceMotion)) {
                proxy.scrollTo(Self.footerID, anchor: .bottom)
            }
        }
    }

    private func failure(_ error: APIError) -> some View {
        let errorCase = SessionsCopy.errorCase(error)
        return EmptyState(
            ErrorCopy.message(for: errorCase), symbol: ErrorCopy.symbol(for: errorCase), placement: .center,
            actionTitle: ErrorCopy.isRetryable(errorCase) ? CommonCopy.retry : nil, actionSymbol: "arrow.clockwise"
        ) { Task { await model.retry(using: store) } }
        .task(id: error) {
            if error == .notFound { await leaveMissingSession() }
        }
    }

    /// A 404: the session is gone. Say so, reload the list, and go back to it (DESIGN §10).
    private func leaveMissingSession() async {
        toasts.show(ToastItem(ErrorCopy.message(for: .notFound), symbol: ErrorCopy.symbol(for: .notFound), duration: 4))
        await store.forget(target.sessionID)
        if let closeTranscript {
            closeTranscript()
        } else {
            dismiss()
        }
    }

    // MARK: Header

    private var header: some View {
        TranscriptHeader(
            session: session, target: target, agent: agent,
            agentTitle: target.agentTitle, agentSpan: target.isAgent ? model.loadedSpan : nil, showsInfo: $showsInfo, back: back,
            openPR: { pr in if let url = pr.url.flatMap(URL.init(string:)) { openURL(url) } })
    }

    /// From a sub-agent back to its session: the detail column's own back on the Mac, a pop
    /// where the sub-agent was pushed.
    private var back: (() -> Void)? {
        guard target.isAgent else { return nil }
        if let agentBack { return { agentBack() } }
        return { dismiss() }
    }

    // MARK: Blocks

    @ViewBuilder
    private func block(_ message: Message, previous: Message?) -> some View {
        let isMatch = model.currentMatch == message.index
        let isHighlighted = model.highlighted == message.index
        messageView(message)
            .padding(.top, topSpacing(for: message, previous: previous))
            .background {
                if isMatch || isHighlighted {
                    RoundedRectangle(cornerRadius: Radius.card, style: .continuous)
                        .fill(Color.hub.tint.opacity(isMatch ? 0.16 : 0.12))
                        .padding(.horizontal, -Spacing.s)
                        .padding(.top, topSpacing(for: message, previous: previous) - Spacing.s)
                        .padding(.bottom, -Spacing.s)
                        .transition(.opacity)
                }
            }
            .animation(HubMotion.adapted(.easeOut(duration: 0.6), reduceMotion: reduceMotion), value: isHighlighted)
            .contextMenu { contextMenu(for: message) }
    }

    @ViewBuilder
    private func messageView(_ message: Message) -> some View {
        switch (message.role, message.kind) {
        case (.user, .prompt), (.user, .command), (.user, .shell):
            PromptBlock(message: message, inAgent: target.isAgent)
        case (_, .tools):
            let launched = message.agent ?? message.tools?.compactMap(\.agent).first
            VStack(alignment: .leading, spacing: Spacing.s) {
                if launched == nil || (message.tools?.count ?? 0) > 1 {
                    ToolSummaryLine(
                        message: message, showsRetentionNote: model.retentionNoteIndex == message.index,
                        onUnfold: { model.noteUnfolded(message.index) },
                        onShownUnfolded: { model.noteShownUnfolded(message.index) })
                }
                if let launched {
                    AgentLink(agent: launched, messages: detail?.agents.first { $0.stream == launched.stream }?.messages) {
                        open(TranscriptTarget(sessionID: target.sessionID, stream: launched.stream, agentTitle: launched.description))
                    }
                }
            }
        case (_, .question), (_, .plan):
            LabelledAnswerBlock(message: message)
        case (.marker, _), (_, .compact), (_, .turn), (_, .away):
            TranscriptMarker(message: message)
        default:
            if let text = message.text, !text.isEmpty {
                if message.kind == .text {
                    ReplyBlock(text: text)
                } else {
                    LabelledAnswerBlock(message: message)
                }
            }
        }
    }

    private func topSpacing(for message: Message, previous: Message?) -> CGFloat {
        guard let previous else { return 0 }
        switch message.kind {
        case .prompt, .command, .shell: return previous.kind == .turn ? Spacing.l : Spacing.xxl
        case .turn: return Spacing.s
        case .compact: return Spacing.xl
        case .tools: return previous.kind == .tools ? Spacing.s : Spacing.m
        default: return Spacing.l
        }
    }

    @ViewBuilder
    private func contextMenu(for message: Message) -> some View {
        if let text = TranscriptModel.searchableText(of: message), !text.isEmpty {
            Button {
                SessionsClipboard.copy(SessionsCopy.redactedPlain(text))
                toasts.show(ToastItem(SessionsCopy.string("sessions.transcript.toast.message_copied"), symbol: "doc.on.doc", duration: 2))
            } label: {
                Label(SessionsCopy.string("sessions.transcript.action.copy_message"), systemImage: "doc.on.doc")
            }
        }
    }

    @ViewBuilder
    private func edge(_ edge: TranscriptModel.PageEdge) -> some View {
        if model.failed(at: edge) {
            Button {
                Task { await loadEdge(edge) }
            } label: {
                Label(CommonCopy.retry, systemImage: "arrow.clockwise")
                    .font(Font.hub.footnote.weight(.semibold))
            }
            .buttonStyle(.bordered)
            .buttonBorderShape(.capsule)
            .tint(Color.hub.tint)
            .frame(maxWidth: .infinity)
            .padding(.vertical, Spacing.l)
        } else {
            VStack(spacing: Spacing.s) {
                SkeletonRow(seed: edge == .top ? 1 : 3).shimmering()
                SkeletonRow(seed: edge == .top ? 2 : 4).shimmering()
            }
            .padding(.vertical, Spacing.s)
            .accessibilityHidden(true)
            .onAppear { Task { await loadEdge(edge) } }
        }
    }

    // MARK: Prompt chevrons

    /// Every prompt of the session, from its outline, so the chevrons reach prompts that are not
    /// loaded yet; a sub-agent (no outline) uses its loaded prompts.
    private var promptStops: [Int] {
        let outlined = outline.map(\.index)
        return outlined.isEmpty ? model.promptIndices : outlined
    }

    private var showsChevrons: Bool { promptStops.count > 1 }

    /// Where the reading column reaches the bottom trailing corner, the chevrons would cover the
    /// text being read: they show while it scrolls and a moment after, then fade out at rest,
    /// so the column keeps its full width and nothing sits over the text the reader stops on.
    /// On the Mac no thumb covers the text, and VoiceOver or Switch Control must always reach them.
    private var chevronsOverText: Bool {
        #if os(macOS)
        return false
        #else
        if voiceOver || switchControl { return false }
        let chevronSpace = HubSize.touchTarget + Spacing.l + Spacing.s
        return measured.value > 0 && measured.value < HubSize.readingWidth + 2 * chevronSpace
        #endif
    }

    private var chevronsHidden: Bool { chevronsOverText && !chevronsAwake }

    private var promptChevrons: some View {
        Group {
            if showsChevrons {
                VStack(spacing: 0) {
                    Button {
                        if let index = previousPrompt { Task { await reveal(index) } }
                    } label: {
                        Label(SessionsCopy.string("sessions.transcript.prompt.previous"), systemImage: "chevron.up")
                            .labelStyle(.iconOnly)
                            .frame(width: HubSize.touchTarget, height: HubSize.touchTarget)
                            .contentShape(.rect)
                    }
                    .disabled(previousPrompt == nil)
                    .keyboardShortcut(.upArrow, modifiers: [.command, .option])
                    Divider().frame(width: Spacing.xxl)
                    Button {
                        if let index = nextPrompt { Task { await reveal(index) } }
                    } label: {
                        Label(SessionsCopy.string("sessions.transcript.prompt.next"), systemImage: "chevron.down")
                            .labelStyle(.iconOnly)
                            .frame(width: HubSize.touchTarget, height: HubSize.touchTarget)
                            .contentShape(.rect)
                    }
                    .disabled(nextPrompt == nil)
                    .keyboardShortcut(.downArrow, modifiers: [.command, .option])
                }
                .font(.hub.rowTitleUnread)
                .buttonStyle(.plain)
                .foregroundStyle(Color.hub.tint)
                .background(.regularMaterial, in: .capsule)
                .hubFloatingShadow()
                .padding(Spacing.l)
                .opacity(chevronsHidden ? 0 : 1)
                .offset(x: chevronsHidden ? Spacing.l : 0)
                .allowsHitTesting(!chevronsHidden)
            }
        }
    }

    private var currentPrompt: Int? {
        guard let scrolledID, scrolledID >= 0 else { return promptStops.first }
        return promptStops.last { $0 <= scrolledID }
    }

    private var previousPrompt: Int? {
        guard let current = scrolledID, current >= 0 else { return nil }
        return promptStops.last { $0 < current }
    }

    private var nextPrompt: Int? {
        let current = scrolledID ?? Self.headerID
        return promptStops.first { $0 > current }
    }

    // MARK: Toolbar

    @ToolbarContentBuilder
    private var toolbar: some ToolbarContent {
        if target.isAgent, let agentBack {
            ToolbarItem(placement: .navigation) {
                Button {
                    agentBack()
                } label: {
                    Label(SessionsCopy.string("sessions.transcript.agent.back"), systemImage: "chevron.backward")
                }
                .keyboardShortcut("[", modifiers: .command)
                .help(session.map(SessionsCopy.title(of:)) ?? SessionsCopy.title)
            }
        }
        ToolbarItemGroup(placement: .primaryAction) {
            if !outline.isEmpty {
                Button {
                    showsOutline.toggle()
                } label: {
                    Label(SessionsCopy.string("sessions.transcript.outline"), systemImage: "list.bullet")
                }
                .keyboardShortcut("0", modifiers: [.command, .option])
            }
            Button {
                showsFind ? closeFind() : openFind()
            } label: {
                Label(SessionsCopy.string("sessions.transcript.find"), systemImage: "magnifyingglass")
            }
            .keyboardShortcut("f", modifiers: .command)
            Menu {
                actionsMenu
            } label: {
                Label(CommonCopy.more, systemImage: "ellipsis")
            }
        }
    }

    @ViewBuilder
    private var actionsMenu: some View {
        if let command = resumeCommand {
            Button {
                copyResume(command)
            } label: {
                Label(SessionsCopy.string("sessions.session.action.copy_resume"), systemImage: "terminal")
            }
        }
        Button {
            router.open(.dev(.delegate(.init(kind: .session, id: target.sessionID), mode: .continue)))
        } label: {
            Label(SessionsCopy.string("sessions.transcript.action.handoff"), systemImage: Feature.handoffs.symbol)
        }
        ShareLink(item: shareExport, preview: SharePreview(navigationTitle)) {
            Label(SessionsCopy.string("sessions.transcript.action.share"), systemImage: "square.and.arrow.up")
        }
        if let prs = session?.prs, !prs.isEmpty {
            Divider()
            ForEach(prs, id: \.self) { pr in
                if let url = pr.url.flatMap(URL.init(string:)) {
                    Button {
                        openURL(url)
                    } label: {
                        Label(SessionsCopy.string("sessions.session.action.open_pr \(SessionsCopy.prLabel(pr))"), systemImage: "arrow.triangle.pull")
                    }
                }
            }
        }
        if !target.isAgent {
            Divider()
            if remote.isAvailable {
                Button {
                    router.open(.sessions(.rights(id: target.sessionID)))
                } label: {
                    Label(SessionsRemoteCopy.string("sessions.remote.rights.title"), systemImage: "checkmark.shield")
                }
            }
            Button {
                showsInfo = true
                pin.release()
                scrolledID = Self.headerID
            } label: {
                Label(SessionsCopy.string("sessions.transcript.info"), systemImage: "info.circle")
            }
        }
    }

    // MARK: Values

    private var navigationTitle: String {
        if target.isAgent {
            let name = agent?.description ?? target.agentTitle ?? agent?.type ?? SessionsCopy.string("sessions.transcript.agent")
            return SessionsCopy.string("sessions.transcript.agent.title \(name)")
        }
        return session.map(SessionsCopy.title(of:)) ?? SessionsCopy.title
    }

    /// On iPhone the header already shows the title: the bar takes it only once the header has
    /// scrolled away, so the cover display does not spend two lines on it.
    private var barTitle: String {
        #if os(iOS)
        guard let scrolledID, scrolledID != Self.headerID else { return "" }
        #endif
        return navigationTitle
    }

    private var outline: [OutlineEntry] {
        if target.isAgent {
            return model.messages.filter { $0.role == .user && $0.kind == .prompt }.map {
                OutlineEntry(index: $0.index, ts: $0.ts, text: String(($0.text ?? "").prefix(140)))
            }
        }
        return detail?.outline ?? []
    }

    private var resumeCommand: String? {
        target.isAgent ? nil : ResumeCommand.command(for: target.sessionID)
    }

    /// ⌘C on a transcript copies its resume command, the session's "link".
    private var itemActions: ItemActions {
        var actions = ItemActions()
        if let command = resumeCommand {
            actions.copyLink = { copyResume(command) }
        }
        return actions
    }

    /// Built only when the share target asks for the text, after reading the whole stream.
    private var shareExport: TranscriptExport {
        let model = model
        let store = store
        let title = navigationTitle
        return TranscriptExport {
            let ages = RelativeAge()
            return await model.exportText(using: store, title: title) { ages.clock($0) }
        }
    }

    // MARK: Actions

    /// Runs each time the view appears; the anchor (search hit, find match) is taken only once,
    /// so a return from a pushed sub-agent stays where the reading was.
    private func load() async {
        async let detail: Void = store.loadDetail(target.sessionID)
        await model.load(using: store)
        if showsFind { await model.loadWholeStream(using: store) }
        if let anchor = model.takeAnchor(findOpen: showsFind) {
            if showsFind {
                jump(to: anchor)
            } else {
                pin.release()
                scrolledID = anchor
                try? await Task.sleep(for: .seconds(2))
                model.highlighted = nil
            }
        }
        await detail
    }

    private func refreshTranscript() async {
        await store.loadDetail(target.sessionID)
        await model.refreshTail(using: store)
    }

    private func loadEdge(_ edge: TranscriptModel.PageEdge) async {
        switch edge {
        case .top: await model.loadEarlier(using: store)
        case .bottom: await model.loadLater(using: store)
        }
    }

    private func reveal(_ index: Int) async {
        if await model.reveal(index, using: store) { jump(to: index) }
    }

    private func jump(to index: Int) {
        pin.release()
        withAnimation(HubMotion.adapted(.easeInOut(duration: 0.35), reduceMotion: reduceMotion)) {
            scrolledID = index
        }
    }

    private func open(_ agent: TranscriptTarget) {
        if let openTranscript {
            openTranscript(agent)
        } else {
            pushedAgent = agent
        }
    }

    /// Find covers the whole stream: the rest of it is read as the bar opens.
    /// The field takes the focus once the bar is in the hierarchy, not in the update that adds it.
    private func openFind() {
        if showsFind {
            findFocused = true
        } else {
            focusFindOnAppear = true
            withAnimation(HubMotion.adapted(HubMotion.spring, reduceMotion: reduceMotion)) { showsFind = true }
        }
        Task { await model.loadWholeStream(using: store) }
    }

    private func closeFind() {
        withAnimation(HubMotion.adapted(HubMotion.spring, reduceMotion: reduceMotion)) { showsFind = false }
        model.findText = ""
        findFocused = false
    }

    private func copyResume(_ command: String) {
        SessionsClipboard.copy(command)
        toasts.show(ToastItem(SessionsCopy.string("sessions.session.toast.resume_copied"), symbol: "terminal", duration: 2.5))
    }
}

/// ⌘F and ⌘R of a transcript shown on its own (a deep link); inside Sessions the screen
/// publishes them for the list and the transcript together.
private struct TranscriptSectionActions: ViewModifier {
    let isPublished: Bool
    let find: @MainActor () -> Void
    let refresh: @MainActor () async -> Void

    func body(content: Content) -> some View {
        if isPublished {
            content.menuBarActions(\.sectionActions, SectionActions(find: find, refresh: refresh))
        } else {
            content
        }
    }
}

/// "Partager le texte": the transcript as plain text, produced when the share target asks for it.
struct TranscriptExport: Transferable, Sendable {
    let text: @MainActor @Sendable () async -> String

    static var transferRepresentation: some TransferRepresentation {
        DataRepresentation(exportedContentType: .utf8PlainText) { (export: TranscriptExport) in
            Data(await export.text().utf8)
        }
    }
}

extension View {
    /// The 680 pt reading column, centred, with the screen margin (DESIGN §6.7, §19.2 rule 6).
    func readingColumn() -> some View {
        #if os(macOS)
        let margin = Spacing.macDetailMargin
        #else
        let margin = Spacing.screenMargin
        #endif
        return frame(maxWidth: HubSize.readingWidth, alignment: .leading)
            .padding(.horizontal, margin)
            .padding(.top, Spacing.l)
            .frame(maxWidth: .infinity)
    }
}

// MARK: - Header

/// Title, then repo, branch, computer, dates, duration and PRs; version and entrypoint in the
/// info popover. A sub-agent shows only what is its own: repo and branch, its message count
/// and, once its stream is loaded, its own times; the kicker leads back to the session.
struct TranscriptHeader: View {
    let session: SessionSummary?
    let target: TranscriptTarget
    let agent: SessionAgent?
    let agentTitle: String?
    var agentSpan: (start: Date, end: Date)?
    @Binding var showsInfo: Bool
    var back: (() -> Void)?
    let openPR: (SessionPR) -> Void

    private let ages = RelativeAge()
    #if os(iOS)
    @Environment(\.horizontalSizeClass) private var sizeClass
    private var isNarrow: Bool { sizeClass == .compact }
    #else
    private let isNarrow = false
    #endif

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            if target.isAgent {
                agentKicker
            }
            Text(title)
                .font(.hub.stateSentence)
                .foregroundStyle(session?.displayTitle == nil && !target.isAgent ? .secondary : .primary)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            if let session {
                TimelineView(.periodic(from: .now, by: 60)) { timeline in
                    if target.isAgent {
                        agentChips(session, now: timeline.date)
                    } else {
                        chips(session, now: timeline.date)
                    }
                }
            } else {
                SkeletonRow(seed: 2).shimmering().accessibilityHidden(true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var title: String {
        if target.isAgent {
            return agent?.description ?? agentTitle ?? agent?.type ?? SessionsCopy.string("sessions.transcript.agent")
        }
        return session.map(SessionsCopy.title(of:)) ?? SessionsCopy.title
    }

    /// "Agent Explore · <session>", the session's title leading back to it.
    private var agentKicker: some View {
        HStack(spacing: Spacing.xs) {
            Image(systemName: "arrow.triangle.branch")
            Text(SessionsCopy.string("sessions.transcript.agent.kicker \(agent?.type ?? SessionsCopy.string("sessions.transcript.agent"))"))
            if let session {
                Text("·")
                if let back {
                    Button(action: back) {
                        Text(SessionsCopy.title(of: session))
                            .lineLimit(1)
                            .foregroundStyle(Color.hub.tint)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(SessionsCopy.string("sessions.transcript.agent.back_to \(SessionsCopy.title(of: session))"))
                } else {
                    Text(SessionsCopy.title(of: session)).lineLimit(1)
                }
            }
        }
        .font(.hub.kicker)
        .foregroundStyle(.secondary)
    }

    private func agentChips(_ session: SessionSummary, now: Date) -> some View {
        FlowLayout(spacing: Spacing.s, lineSpacing: Spacing.s) {
            if let place = session.place {
                Chip(place, symbol: "folder", monospaced: true)
            }
            if let branch = session.branch, !branch.isEmpty {
                Chip(branch, symbol: "arrow.triangle.branch", monospaced: true, truncation: .middle)
            }
            if let agent {
                Chip(SessionsCopy.string("sessions.transcript.agent.messages \(agent.messages)"), symbol: "text.bubble")
            }
            if let agentSpan, let span = SessionsCopy.span(from: agentSpan.start, to: agentSpan.end, now: now) {
                Chip(span, symbol: "calendar")
            }
        }
    }

    private func chips(_ session: SessionSummary, now: Date) -> some View {
        FlowLayout(spacing: Spacing.s, lineSpacing: Spacing.s) {
            if session.open {
                Chip(SessionsCopy.string("sessions.transcript.open_on \(session.machine)"), symbol: "circle.fill", tone: .status(.ready))
            }
            if let place = session.place {
                Chip(place, symbol: "folder", monospaced: true)
            }
            if let branch = session.branch, !branch.isEmpty {
                Chip(branch, symbol: "arrow.triangle.branch", monospaced: true, truncation: .middle)
            }
            if !session.open {
                Chip(session.machine, symbol: SessionsCopy.machineSymbol(session.machine))
            }
            let span = SessionsCopy.span(from: session.startedAt, to: session.lastAt, now: now)
            let duration = SessionsCopy.duration(from: session.startedAt, to: session.lastAt)
            if isNarrow, let span, let duration {
                Chip("\(span) · \(duration)", symbol: "calendar")
            } else {
                if let span {
                    Chip(span, symbol: "calendar")
                }
                if let duration {
                    Chip(duration, symbol: "clock")
                }
            }
            ForEach(session.prs, id: \.self) { pr in
                Button {
                    openPR(pr)
                } label: {
                    Chip(pr.label, symbol: "arrow.triangle.pull", tone: .tint, monospaced: true)
                }
                .buttonStyle(.plain)
                .disabled(pr.url == nil)
                .accessibilityLabel(SessionsCopy.string("sessions.row.open_pr \(pr.label)"))
            }
            Button {
                showsInfo = true
            } label: {
                Image(systemName: "info.circle")
                    .font(.hub.chip)
                    .foregroundStyle(Color.hub.tint)
                    .padding(Spacing.xs)
                    .hubTouchTarget()
            }
            .buttonStyle(.plain)
            .accessibilityLabel(SessionsCopy.string("sessions.transcript.info"))
            .popover(isPresented: $showsInfo) {
                TranscriptInfo(session: session)
                    .presentationCompactAdaptation(.popover)
            }
        }
    }
}

private struct TranscriptInfo: View {
    let session: SessionSummary

    var body: some View {
        Grid(alignment: .leading, horizontalSpacing: Spacing.l, verticalSpacing: Spacing.s) {
            row("sessions.transcript.info.version", session.version.map { "Claude Code \($0)" })
            row("sessions.transcript.info.entrypoint", SessionsCopy.entrypoint(session.entrypoint))
            row("sessions.transcript.info.kind", SessionsCopy.named("sessions.transcript.info.kind.\(session.kind.rawValue)"))
            GridRow(alignment: .firstTextBaseline) {
                Text(SessionsCopy.named("sessions.transcript.info.counts")).foregroundStyle(.secondary)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(SessionsCopy.string("sessions.transcript.info.prompts \(session.prompts)"))
                    Text(SessionsCopy.string("sessions.transcript.info.messages \(session.messages)"))
                }
            }
            if session.agents > 0 {
                row("sessions.transcript.info.agents", SessionsCopy.string("sessions.transcript.agent.count \(session.agents)"))
            }
            GridRow {
                Text(SessionsCopy.string("sessions.transcript.info.id"))
                    .foregroundStyle(.secondary)
                Text(session.id)
                    .font(.hub.ref(.caption))
                    .textSelection(.enabled)
                    .lineLimit(2)
            }
        }
        .font(.hub.footnote)
        .padding(Spacing.l)
        .frame(minWidth: SessionsMetrics.infoMinWidth, idealWidth: SessionsMetrics.infoIdealWidth, alignment: .leading)
    }

    @ViewBuilder
    private func row(_ key: String, _ value: String?) -> some View {
        if let value {
            GridRow(alignment: .firstTextBaseline) {
                Text(SessionsCopy.named(key)).foregroundStyle(.secondary)
                Text(value).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

// MARK: - Find bar

/// ⌘F: a field over the transcript, "2 sur 5", previous and next (⇧⌘G, ⌘G). It covers the whole
/// session: while the rest of it is read the count waits, and if it cannot be read the bar says
/// that only the loaded part is searched.
struct TranscriptFindBar: View {
    @Bindable var model: TranscriptModel
    var focused: FocusState<Bool>.Binding
    let jump: (Int) -> Void
    let close: () -> Void

    @Environment(\.dynamicTypeSize) private var typeSize

    /// At accessibility sizes the field takes its own row, so the controls never squeeze it.
    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            if typeSize.isAccessibilitySize {
                field
                HStack(spacing: Spacing.s) {
                    Spacer(minLength: 0)
                    controls
                }
            } else {
                HStack(spacing: Spacing.s) {
                    field
                    controls
                }
            }
            if model.coverage == .failed {
                Label(SessionsCopy.string("sessions.transcript.find.partial"), systemImage: "exclamationmark.circle")
                    .font(.hub.meta)
                    .foregroundStyle(.secondary)
            }
        }
        .buttonStyle(.borderless)
        .tint(Color.hub.tint)
        .padding(.horizontal, Spacing.screenMargin)
        .padding(.vertical, Spacing.s)
        .background(.bar)
        .overlay(alignment: .bottom) { Divider() }
        .onChange(of: model.currentMatch) { _, index in if let index { jump(index) } }
    }

    @ViewBuilder
    private var controls: some View {
        Button {
            if let index = model.previousMatch() { jump(index) }
        } label: {
            Label(SessionsCopy.string("sessions.transcript.find.previous"), systemImage: "chevron.up").labelStyle(.iconOnly)
        }
        .keyboardShortcut("g", modifiers: [.command, .shift])
        .disabled(model.matches.isEmpty)
        .hubTouchTarget()
        Button {
            if let index = model.nextMatch() { jump(index) }
        } label: {
            Label(SessionsCopy.string("sessions.transcript.find.next"), systemImage: "chevron.down").labelStyle(.iconOnly)
        }
        .keyboardShortcut("g", modifiers: .command)
        .disabled(model.matches.isEmpty)
        .hubTouchTarget()
        Button(CommonCopy.close, action: close)
            .keyboardShortcut(.escape, modifiers: [])
            .font(.hub.rowTitleUnread)
    }

    private var field: some View {
        HStack(spacing: Spacing.xs) {
            Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
            TextField(SessionsCopy.string("sessions.transcript.find.prompt"), text: $model.findText)
                .textFieldStyle(.plain)
                .focused(focused)
                .submitLabel(.search)
                .onSubmit { if let index = model.nextMatch() { jump(index) } }
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
                .autocorrectionDisabled()
            if model.coverage == .loading {
                ProgressView()
                    .controlSize(.small)
                    .accessibilityLabel(SessionsCopy.string("sessions.transcript.find.loading"))
            } else if !model.findText.isEmpty {
                Text(count)
                    .font(.hub.meta)
                    .foregroundStyle(.secondary)
                    .contentTransition(.numericText())
                    .fixedSize()
            }
        }
        .padding(.horizontal, Spacing.m)
        .frame(minHeight: SessionsMetrics.findFieldHeight)
        .background(.fill.tertiary, in: .rect(cornerRadius: Radius.control, style: .continuous))
    }

    private var count: String {
        guard let position = model.matchPosition else { return SessionsCopy.string("sessions.transcript.find.none") }
        return SessionsCopy.string("sessions.transcript.find.count \(position) \(model.matches.count)")
    }
}

// MARK: - Outline

/// "Sommaire": the prompts of the session; a sheet on iPhone, the inspector column on the Mac.
struct TranscriptOutline: View {
    let entries: [OutlineEntry]
    let current: Int?
    let select: (Int) -> Void

    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            TranscriptOutlineList(entries: entries, current: current, select: select)
                .navigationTitle(SessionsCopy.string("sessions.transcript.outline"))
                #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button {
                            dismiss()
                        } label: {
                            Label(CommonCopy.close, systemImage: "xmark")
                        }
                    }
                }
                #endif
        }
    }
}

/// The numbered prompts of the Sommaire, the current one tinted.
struct TranscriptOutlineList: View {
    let entries: [OutlineEntry]
    let current: Int?
    let select: (Int) -> Void

    private let ages = RelativeAge()

    var body: some View {
        List {
            ForEach(Array(entries.enumerated()), id: \.element.id) { position, entry in
                Button {
                    select(entry.index)
                } label: {
                    HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                        Text("\(position + 1)")
                            .font(.hub.number(.footnote))
                            .foregroundStyle(entry.index == current ? Color.hub.tint : .secondary)
                            .frame(minWidth: HubSize.statusGlyph, alignment: .trailing)
                        VStack(alignment: .leading, spacing: Spacing.xxs) {
                            Text(SessionsCopy.redacted(entry.text))
                                .font(.hub.rowTitle)
                                .foregroundStyle(.primary)
                                .lineLimit(3)
                                .multilineTextAlignment(.leading)
                            if let ts = entry.ts {
                                Text(ages.clock(ts)).font(.hub.meta).foregroundStyle(.secondary)
                            }
                        }
                    }
                    .padding(.vertical, Spacing.xxs)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .listRowBackground(entry.index == current ? Color.hub.tint.opacity(0.12) : nil)
                .accessibilityAddTraits(entry.index == current ? .isSelected : [])
            }
        }
        .listStyle(.plain)
        .overlay {
            if entries.isEmpty {
                EmptyState(SessionsCopy.string("sessions.transcript.outline.empty"), placement: .center)
            }
        }
    }
}

/// The `.outline(id)` route on its own (a sheet the router presents): picking a prompt opens the
/// transcript there.
struct TranscriptOutlineRoute: View {
    let sessionID: String
    @Environment(SessionsStore.self) private var store
    @Environment(Router.self) private var router

    var body: some View {
        TranscriptOutline(entries: store.detail(sessionID).value?.outline ?? [], current: nil) { index in
            router.dismiss()
            router.open(.sessions(.transcript(id: sessionID, message: index)))
        }
        .task { await store.loadDetail(sessionID) }
    }
}
