import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI

/// Sessions: the list with its filters and search, and the transcript beside it when there is
/// room (DESIGN §6.7, §19.4). On iPhone the transcript is pushed on the shell's path, which
/// shows it beside the list when there are two panes; on the Mac they are
/// the list and detail columns of DESIGN §3.3. The selection is the router's detail on the Mac;
/// on iPhone it waits in the store, per screen, for the router's pane selection.
struct SessionsScreen: View {
    var initialQuery: String?
    @State private var query = ""
    @State private var scope: SessionSearchQuery.Scope = .all
    /// On the Mac, the sub-agent shown in place of its session; the session's row stays selected.
    @State private var agent: TranscriptTarget?
    @State private var requests = TranscriptRequests()
    @FocusState private var searchFocused: Bool

    @Environment(SessionsStore.self) private var store
    @Environment(Router.self) private var router
    #if os(iOS)
    /// The tab's panes, which hold this list.
    @Environment(\.paneContext) private var tabPanes
    #endif

    init(initialQuery: String? = nil, agent: TranscriptTarget? = nil) {
        self.initialQuery = initialQuery
        _query = State(initialValue: initialQuery ?? SessionsLaunch.query ?? "")
        let launched = SessionsLaunch.applied ? nil : SessionsLaunch.selection
        _agent = State(initialValue: agent ?? launched.flatMap { $0.isAgent ? $0 : nil })
    }

    /// The list and a search route each keep their own open transcript.
    private var screenKey: String { initialQuery.map { "search:\($0)" } ?? "list" }

    /// The transcript the detail shows, opened at its message.
    private var detailTarget: TranscriptTarget? {
        #if os(macOS)
        TranscriptTarget(route: router.detail)
        #else
        store.selection(for: screenKey)
        #endif
    }

    /// On the Mac the list highlights the session's row whatever message or sub-agent the detail
    /// shows; choosing a row (or another row) leaves the sub-agent that was shown. A search hit
    /// inside a sub-agent selects its session and shows the sub-agent over it, at the message.
    private var selection: Binding<TranscriptTarget?> {
        #if os(macOS)
        Binding {
            detailTarget.map { .session($0.sessionID) }
        } set: { target in
            let route = SessionsMacSelection(target)
            agent = route.agent
            router.showDetail(route.detail?.route)
        }
        #else
        // The shell's panes hold the path: a chosen session is pushed on it (the detail pane
        // when there are two), as a stack cannot hold another stack of this screen's own.
        Binding { store.selection(for: screenKey) } set: { target in
            store.select(target, for: screenKey)
            if let target { router.open(target.route) }
        }
        #endif
    }

    private var shownTranscript: TranscriptTarget? {
        #if os(macOS)
        agent ?? detailTarget
        #else
        detailTarget
        #endif
    }

    var body: some View {
        panes
            .environment(\.sessionsRequests, requests)
            .environment(\.sessionsHostsActions, true)
            .environment(\.closeTranscript, CloseTranscriptAction { close() })
            .menuBarActions(\.sectionActions, SectionActions(find: { find() }, refresh: { await refresh() }))
            .onAppear(perform: applyLaunch)
    }

    @ViewBuilder
    private var panes: some View {
        #if os(iOS)
        browser
            .environment(\.paneContext, listContext)
        #else
        HStack(spacing: 0) {
            browser
                .frame(minWidth: SessionsMetrics.listMinWidth, idealWidth: SessionsMetrics.listIdealWidth, maxWidth: SessionsMetrics.listMaxWidth)
            Divider().ignoresSafeArea()
            Group {
                if let agent {
                    TranscriptScreen(target: agent)
                        .id(agent)
                        .environment(\.agentBack, AgentBackAction { self.agent = nil })
                } else if let target = detailTarget {
                    TranscriptScreen(target: target)
                        .id(target)
                } else {
                    EmptyState.nothingSelected
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Color.hubBackground)
            .environment(\.openTranscript, OpenTranscriptAction { agent = $0 })
        }
        .background {
            if shownTranscript == nil {
                Button(SessionsCopy.string("sessions.search.prompt")) { searchFocused = true }
                    .keyboardShortcut("f", modifiers: .command)
                    .opacity(0)
                    .accessibilityHidden(true)
            }
        }
        #endif
    }

    #if os(iOS)
    /// The tab's panes speak in routes, the rows in transcripts: a row opens its transcript's
    /// route one level below this list (beside it on the unfolded Duo, pushed otherwise), and
    /// stays highlighted while that transcript is open.
    private var listContext: PaneContext {
        let outer = tabPanes
        let open = (outer.selected?.base as? Route).flatMap { TranscriptTarget(route: $0) }
        return PaneContext(isSplit: outer.isSplit, selected: open.map(AnyHashable.init)) { value in
            guard let target = value.base as? TranscriptTarget else { return }
            store.select(target, for: screenKey)
            outer.select(target.route)
        }
    }
    #endif

    private var browser: some View {
        SessionsBrowser(query: $query, scope: $scope, selection: selection, searchFocused: $searchFocused)
    }

    /// ⌘F finds in the open transcript, else goes to the list's search field (DESIGN §3.4).
    private func find() {
        if shownTranscript != nil {
            requests.find += 1
        } else {
            searchFocused = true
        }
    }

    private func refresh() async {
        if shownTranscript != nil { requests.refresh += 1 }
        await store.refresh()
        await store.refreshFacets()
    }

    private func close() {
        agent = nil
        selection.wrappedValue = nil
    }

    private func applyLaunch() {
        guard !SessionsLaunch.applied, let target = SessionsLaunch.selection else { return }
        SessionsLaunch.applied = true
        #if os(macOS)
        router.showDetail(SessionsMacSelection(target).detail?.route)
        #else
        selection.wrappedValue = target
        #endif
    }
}

/// What a Mac selection puts in the router's detail and in the screen's sub-agent state: a
/// sub-agent target keeps its stream and message in `agent`, its session goes to the router.
struct SessionsMacSelection: Equatable {
    var detail: TranscriptTarget?
    var agent: TranscriptTarget?

    init(_ target: TranscriptTarget?) {
        if let target, target.isAgent {
            detail = .session(target.sessionID)
            agent = target
        } else {
            detail = target
            agent = nil
        }
    }
}

/// Counters the screen bumps so the transcript it shows runs ⌘F or ⌘R.
struct TranscriptRequests: Equatable {
    var find = 0
    var refresh = 0
}

/// The list column: filters, day groups, footer, and search over it.
struct SessionsBrowser: View {
    @Binding var query: String
    @Binding var scope: SessionSearchQuery.Scope
    @Binding var selection: TranscriptTarget?
    var searchFocused: FocusState<Bool>.Binding

    @Environment(SessionsStore.self) private var store
    @Environment(SessionsRemoteStore.self) private var remote
    @Environment(Router.self) private var router
    @State private var searchPresented = SessionsLaunch.searchPresented

    var body: some View {
        content
            .navigationTitle(SessionsCopy.title)
            .toolbar {
                if remote.isAvailable, remote.overview != nil {
                    ToolbarItem(placement: .primaryAction) {
                        Button {
                            router.open(.sessions(.newSession))
                        } label: {
                            Label(SessionsRemoteCopy.string("sessions.remote.new.title"), systemImage: "plus")
                        }
                        .keyboardShortcut("n", modifiers: [.command, .shift])
                        .accessibilityIdentifier("NewSession")
                    }
                }
                ToolbarItem(placement: .primaryAction) {
                    SessionsFilterMenu(control: store.filterControl)
                }
            }
            .task {
                if store.state.value == nil || !store.state.isFresh { await store.refresh() }
                if store.facets.value == nil { await store.refreshFacets() }
            }
            .task {
                await remote.refreshOverview()
                while !Task.isCancelled, remote.isAvailable {
                    await remote.refreshPending()
                    try? await Task.sleep(for: .seconds(15))
                }
            }
            .refreshable {
                await store.refresh()
                await store.refreshFacets()
            }
    }

    /// iPhone: the system search field under the title. Mac: a field at the top of the list, since
    /// the window's toolbar already holds the shell's search field and a window takes one only.
    @ViewBuilder private var content: some View {
        #if os(iOS)
        SessionsBrowserContent(query: $query, scope: $scope, selection: $selection)
            .searchable(
                text: $query, isPresented: $searchPresented, placement: .navigationBarDrawer(displayMode: .always),
                prompt: Text(SessionsCopy.string("sessions.search.prompt")))
            .searchFocused(searchFocused)
            .onSubmit(of: .search) { store.remember(search: query) }
        #else
        // The list stays until a query is typed: following the field's focus here swapped the
        // list and the search home in a loop whenever the window was not key.
        SessionsBrowserContent(query: $query, scope: $scope, selection: $selection, searchActive: false)
        .safeAreaInset(edge: .top, spacing: 0) {
            TextField(SessionsCopy.string("sessions.search.prompt"), text: $query)
                .textFieldStyle(.roundedBorder)
                .focused(searchFocused)
                .onSubmit { store.remember(search: query) }
                .onExitCommand { searchFocused.wrappedValue = false }
                .padding(.horizontal, Spacing.m)
                .padding(.vertical, Spacing.s)
                .background(.bar)
                .onAppear { if searchPresented { searchFocused.wrappedValue = true } }
        }
        #endif
    }
}

/// Inside `.searchable` on iPhone, so it can tell an empty but active search field from the
/// plain list; the Mac's own field says so with `searchActive`.
private struct SessionsBrowserContent: View {
    @Binding var query: String
    @Binding var scope: SessionSearchQuery.Scope
    @Binding var selection: TranscriptTarget?
    var searchActive: Bool?

    @Environment(\.isSearching) private var isSearching
    @Environment(SessionsStore.self) private var store

    var body: some View {
        let trimmed = query.trimmingCharacters(in: .whitespacesAndNewlines)
        Group {
            if !trimmed.isEmpty {
                SessionSearchResults(
                    query: SessionSearchQuery(trimmed, scope: scope), scope: $scope, selection: $selection,
                    searching: SessionSearching(store: store), onPick: { store.remember(search: trimmed) })
            } else if searchActive ?? isSearching {
                let sessions = store.state.value?.sessions ?? []
                SessionSearchHome(
                    query: $query, scope: $scope, selection: $selection, recents: store.recentSearches,
                    clearRecents: { store.clearRecentSearches() },
                    suggestions: SessionSearchHome.suggestions(facets: store.facets.value, sessions: sessions),
                    latest: Array(sessions.prefix(5)))
            } else {
                SessionsList(selection: $selection)
            }
        }
        .animation(.default, value: trimmed.isEmpty)
    }
}

// MARK: - The list

struct SessionsList: View {
    @Binding var selection: TranscriptTarget?

    @Environment(SessionsStore.self) private var store

    var body: some View {
        SessionsSelectableList(selection: $selection) {
            filterRow
            if let banner { banner.sessionsBannerRow() }
            content
        }
    }

    private var filterRow: some View {
        SessionsFilterBar(control: store.filterControl)
            .listRowInsets(EdgeInsets(top: Spacing.xs, leading: 0, bottom: Spacing.xs, trailing: 0))
            .listRowSeparator(.hidden)
            .listRowBackground(Color.clear)
    }

    private var banner: SourceBanner? {
        guard let error = store.state.error, store.state.value != nil else { return nil }
        if error.isConnectivity, let at = store.listCheckedAt { return .offline(dataFrom: at) }
        return .error(SessionsCopy.errorCase(error, lastSync: store.listCheckedAt)) {
            Task { await store.refresh() }
        }
    }

    @ViewBuilder
    private var content: some View {
        switch store.state {
        case .empty:
            SessionsSkeletonRows(count: 6)
        case .failed(let error, nil):
            failure(error)
        default:
            if let page = store.state.value {
                if page.sessions.isEmpty {
                    emptyRow
                } else {
                    rows(page)
                    footer(page)
                }
            }
        }
    }

    private func failure(_ error: APIError) -> some View {
        Group {
            if error.isConnectivity {
                EmptyState.offline { Task { await store.refresh() } }
            } else {
                let errorCase = SessionsCopy.errorCase(error)
                EmptyState(
                    ErrorCopy.message(for: errorCase), symbol: ErrorCopy.symbol(for: errorCase),
                    actionTitle: ErrorCopy.isRetryable(errorCase) ? CommonCopy.retry : nil, actionSymbol: "arrow.clockwise"
                ) { Task { await store.refresh() } }
            }
        }
        .sessionsPlainRow()
    }

    @ViewBuilder
    private var emptyRow: some View {
        let filter = store.filter
        Group {
            if filter.narrowsBeyondKind || filter.kind != .interactive {
                EmptyState(
                    SessionsCopy.string("sessions.empty.filtered"), actionTitle: SessionsCopy.string("sessions.filter.clear"),
                    actionSymbol: "line.3.horizontal.decrease.circle"
                ) { Task { await store.apply(SessionFilter()) } }
            } else {
                EmptyState(SessionsCopy.string("sessions.empty"), detail: SessionsCopy.string("sessions.empty.detail"))
            }
        }
        .sessionsPlainRow()
    }

    @ViewBuilder
    private func rows(_ page: SessionsPage) -> some View {
        let today = HubClock.today(in: .current)
        let lastID = page.sessions.last?.id
        ForEach(SessionDays.group(page.sessions)) { group in
            Section {
                ForEach(group.sessions) { session in
                    SessionLinkRow(session: session)
                        .onAppear {
                            if session.id == lastID, page.nextCursor != nil, !store.loadMoreFailed {
                                Task { await store.loadMore() }
                            }
                        }
                }
            } header: {
                Text(Formatters.dayTitle(group.day, today: today))
                    .hubSectionHeaderStyle()
                    .accessibilityAddTraits(.isHeader)
            }
        }
        if page.nextCursor != nil {
            if store.loadMoreFailed {
                SessionsRetryRow { Task { await store.loadMore() } }
            } else {
                SessionsSkeletonRows(count: 2)
            }
        }
    }

    private func footer(_ page: SessionsPage) -> some View {
        TimelineView(.periodic(from: .now, by: 60)) { timeline in
            VStack(alignment: .leading, spacing: Spacing.xs) {
                if let facets = store.facets.value {
                    let today = HubClock.today(in: .current)
                    let since = facets.indexedSinceDay.map { SessionsCopy.indexedSince($0, today: today) }
                    let count = SessionsCopy.string("sessions.footer.count \(facets.sessions)")
                    Text([since, count].compactMap { $0 }.joined(separator: " · "))
                }
                if let uploads = SessionsCopy.uploads(page.sources.sessions, now: timeline.date) {
                    Label {
                        Text(uploads).monospacedDigit()
                    } icon: {
                        Image(systemName: "arrow.up.circle")
                    }
                    .labelStyle(SessionsFooterLabelStyle())
                    .accessibilityLabel(SessionsCopy.string("sessions.footer.uploads \(uploads)"))
                }
            }
            .font(.hub.footnote)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, Spacing.l)
        }
        .listRowSeparator(.hidden)
        .listRowBackground(Color.clear)
    }
}

private struct SessionsFooterLabelStyle: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.xs) {
            configuration.icon.imageScale(.small)
            configuration.title
        }
    }
}

// MARK: - Shared list pieces

/// A plain list that, on the Mac, selects with the keyboard and the mouse; on iPhone the rows
/// are `PaneLink`s and the selection lives in `AdaptivePanes`.
struct SessionsSelectableList<Content: View>: View {
    @Binding var selection: TranscriptTarget?
    @ViewBuilder var content: Content

    var body: some View {
        #if os(macOS)
        List(selection: $selection) { content }
            .listStyle(.inset)
            .scrollContentBackground(.hidden)
            .background(Color.hubBackground)
        #else
        List { content }
            .listStyle(.plain)
        #endif
    }
}

/// A row that opens a transcript: a `PaneLink` on iPhone, a selectable tag on the Mac.
struct SessionListLink<Label: View>: View {
    let target: TranscriptTarget
    @ViewBuilder var label: Label

    var body: some View {
        #if os(macOS)
        label.tag(target)
        #else
        PaneLink(value: target) { label }
        #endif
    }
}

/// A session row with its actions. Its PR capsules open their PR: inside the row on the Mac,
/// where a list row lets inner buttons through; on iPhone, from buttons laid over the capsules
/// beside the row's link, since a button inside a link's label never gets the tap.
struct SessionLinkRow: View {
    let session: SessionSummary
    var showsLastPrompt = true

    @Environment(\.openURL) private var openURL

    var body: some View {
        link
            .sessionActions(for: session)
    }

    @ViewBuilder
    private var link: some View {
        #if os(macOS)
        SessionListLink(target: .session(session.id)) {
            SessionRow(session: session, showsLastPrompt: showsLastPrompt, openPR: open)
        }
        #else
        SessionListLink(target: .session(session.id)) {
            SessionRow(session: session, showsLastPrompt: showsLastPrompt)
        }
        .overlayPreferenceValue(SessionPRBounds.self) { anchors in
            GeometryReader { proxy in
                ForEach(anchors, id: \.pr) { anchor in
                    let rect = proxy[anchor.bounds]
                    Button {
                        open(anchor.pr)
                    } label: {
                        Color.clear
                            .frame(width: max(rect.width, HubSize.touchTarget), height: max(rect.height, HubSize.touchTarget))
                            .contentShape(.rect)
                    }
                    .buttonStyle(.borderless)
                    .position(x: rect.midX, y: rect.midY)
                    .disabled(anchor.pr.url == nil)
                    .accessibilityLabel(SessionsCopy.string("sessions.row.open_pr \(anchor.pr.label)"))
                }
            }
        }
        #endif
    }

    private func open(_ pr: SessionPR) {
        if let url = pr.url.flatMap(URL.init(string:)) { openURL(url) }
    }
}

/// Where each PR capsule of a row is drawn, for the buttons laid over them on iPhone.
struct SessionPRAnchor {
    let pr: SessionPR
    let bounds: Anchor<CGRect>
}

struct SessionPRBounds: PreferenceKey {
    static let defaultValue: [SessionPRAnchor] = []

    static func reduce(value: inout [SessionPRAnchor], nextValue: () -> [SessionPRAnchor]) {
        value += nextValue()
    }
}

struct SessionsSkeletonRows: View {
    let count: Int

    var body: some View {
        ForEach(0..<count, id: \.self) { index in
            SkeletonRow(seed: index)
                .shimmering()
                .listRowSeparator(.hidden)
                .accessibilityHidden(true)
        }
    }
}

/// In place of the skeleton rows when the next page could not be read.
struct SessionsRetryRow: View {
    let retry: () -> Void

    var body: some View {
        HStack(spacing: Spacing.m) {
            Text(SessionsCopy.string("sessions.list.more_failed"))
                .font(.hub.footnote)
                .foregroundStyle(.secondary)
            Spacer(minLength: Spacing.s)
            Button(action: retry) {
                Label(CommonCopy.retry, systemImage: "arrow.clockwise")
                    .font(Font.hub.footnote.weight(.semibold))
            }
            .buttonStyle(.bordered)
            .buttonBorderShape(.capsule)
            .tint(Color.hub.tint)
        }
        .padding(.vertical, Spacing.s)
        .listRowSeparator(.hidden)
    }
}

extension View {
    func sessionsPlainRow() -> some View {
        listRowInsets(EdgeInsets())
            .listRowSeparator(.hidden)
            .listRowBackground(Color.clear)
    }

    /// Copier la commande de reprise (leading), Créer un handoff and the PRs (trailing), in the
    /// swipes, the context menu and VoiceOver (DESIGN §4.3).
    func sessionActions(for session: SessionSummary) -> some View {
        modifier(SessionActionsModifier(session: session))
    }
}

extension SourceBanner {
    func sessionsBannerRow() -> some View {
        self
            .listRowInsets(EdgeInsets(top: Spacing.xs, leading: Spacing.screenMargin, bottom: Spacing.s, trailing: Spacing.screenMargin))
            .listRowSeparator(.hidden)
            .listRowBackground(Color.clear)
    }
}

struct SessionActionsModifier: ViewModifier {
    let session: SessionSummary
    @Environment(Router.self) private var router
    @Environment(ToastCenter.self) private var toasts
    @Environment(\.openURL) private var openURL

    func body(content: Content) -> some View {
        content.itemActions(leading: leading, trailing: trailing)
    }

    private var leading: [ItemAction] {
        guard let command = ResumeCommand.command(for: session.id) else { return [] }
        return [
            ItemAction(SessionsCopy.string("sessions.session.action.copy_resume"), symbol: "terminal", role: .primary) {
                SessionsClipboard.copy(command)
                toasts.show(ToastItem(SessionsCopy.string("sessions.session.toast.resume_copied"), symbol: "terminal", duration: 2.5))
            }
        ]
    }

    private var trailing: [ItemAction] {
        var actions = [
            ItemAction(SessionsCopy.string("sessions.session.action.handoff"), symbol: Feature.handoffs.symbol) {
                router.open(.dev(.delegate(.init(kind: .session, id: session.id), mode: .continue)))
            }
        ]
        for pr in session.prs {
            guard let url = pr.url.flatMap(URL.init(string:)) else { continue }
            actions.append(ItemAction(SessionsCopy.string("sessions.session.action.open_pr \(SessionsCopy.prLabel(pr))"), symbol: "arrow.triangle.pull") {
                openURL(url)
            })
        }
        return actions
    }
}

extension EnvironmentValues {
    /// On the Mac a sub-agent shows in the detail column in place of its session; elsewhere it
    /// is pushed.
    @Entry var openTranscript: OpenTranscriptAction?
    /// Back from a sub-agent to its session, in the Mac's detail column.
    @Entry var agentBack: AgentBackAction?
    /// Clears the selection when the open transcript no longer exists.
    @Entry var closeTranscript: CloseTranscriptAction?
    @Entry var sessionsRequests = TranscriptRequests()
    /// The Sessions screen publishes ⌘F and ⌘R for the list and its transcript together.
    @Entry var sessionsHostsActions = false
}

/// The closures are fixed for the life of the screen that sets them, so any two compare equal.
struct OpenTranscriptAction: Equatable {
    let perform: @MainActor (TranscriptTarget) -> Void

    @MainActor func callAsFunction(_ target: TranscriptTarget) { perform(target) }

    static func == (lhs: OpenTranscriptAction, rhs: OpenTranscriptAction) -> Bool { true }
}

struct AgentBackAction: Equatable {
    let perform: @MainActor () -> Void

    @MainActor func callAsFunction() { perform() }

    static func == (lhs: AgentBackAction, rhs: AgentBackAction) -> Bool { true }
}

struct CloseTranscriptAction: Equatable {
    let perform: @MainActor () -> Void

    @MainActor func callAsFunction() { perform() }

    static func == (lhs: CloseTranscriptAction, rhs: CloseTranscriptAction) -> Bool { true }
}

/// Sizes of Sessions that `HubDesign` has no token for (listed in the item's report).
enum SessionsMetrics {
    /// The Mac list column (DESIGN §3.3 gives the list 320 to 380 pt).
    static let listMinWidth: CGFloat = 320
    static let listIdealWidth: CGFloat = 360
    static let listMaxWidth: CGFloat = 380
    /// `FilterChip`'s padding, which `HubDesign` keeps inside the component.
    static let chipVerticalPadding: CGFloat = 7
    static let chipHorizontalPadding: CGFloat = 12
    /// Between the lines of a session row, tighter than `Spacing.xs`.
    static let rowLineSpacing: CGFloat = 3
    static let rowLineSpacingMac: CGFloat = 1
    /// The hairline between the kind chips and the menu chips.
    static let chipDividerHeight: CGFloat = 20
    /// The find field and the info popover.
    static let findFieldHeight: CGFloat = 36
    static let infoMinWidth: CGFloat = 260
    static let infoIdealWidth: CGFloat = 300
    /// The tinted rule in front of a search snippet, and the rule of a labelled answer.
    static let snippetRule: CGFloat = 2
    static let answerRule: CGFloat = 3
}

/// Screenshot aids, in mock mode only: `-SessionsOpen <id>[#<message>|@<stream>]` opens a
/// transcript, `-SessionsQuery <text>` starts with a search, `-SessionsSearch 1` with the empty
/// search field active, `-SessionsOutline 1` with the Sommaire, `-SessionsFind <text>` with the
/// find bar, `-SessionsTools 1` with every tools line unfolded, `-SessionsInfo 1` with the info
/// popover, and `-SessionsPageSize <n>` reads transcripts by pages of n. The shell's
/// `-HubRoute` replaces the first two once it exists.
enum SessionsLaunch {
    static var selection: TranscriptTarget? {
        guard isMock, let raw = UserDefaults.standard.string(forKey: "SessionsOpen"), !raw.isEmpty else { return nil }
        if let at = raw.firstIndex(of: "@") {
            return TranscriptTarget(sessionID: String(raw[..<at]), stream: String(raw[raw.index(after: at)...]))
        }
        if let hash = raw.firstIndex(of: "#") {
            return .session(String(raw[..<hash]), message: Int(raw[raw.index(after: hash)...]))
        }
        return .session(raw)
    }

    @MainActor static var applied = false

    static var query: String? {
        guard isMock else { return nil }
        return UserDefaults.standard.string(forKey: "SessionsQuery")
    }

    /// What the Mac snapshot tests ask for in place of launch arguments, by the same keys.
    @MainActor static var preset: [String: String] = [:]

    @MainActor static var searchPresented: Bool { flag("SessionsSearch") }
    @MainActor static var outline: Bool { flag("SessionsOutline") }
    @MainActor static var toolsUnfolded: Bool { flag("SessionsTools") }
    @MainActor static var info: Bool { flag("SessionsInfo") }

    @MainActor static var find: String? {
        if let text = preset["SessionsFind"], !text.isEmpty { return text }
        guard isMock, let text = UserDefaults.standard.string(forKey: "SessionsFind"), !text.isEmpty else { return nil }
        return text
    }

    static var pageSize: Int? {
        guard isMock else { return nil }
        let size = UserDefaults.standard.integer(forKey: "SessionsPageSize")
        return size > 0 ? size : nil
    }

    @MainActor private static func flag(_ key: String) -> Bool {
        preset[key] == "1" || (isMock && UserDefaults.standard.bool(forKey: key))
    }

    private static let isMock = ProcessInfo.processInfo.arguments.contains("-HubMock")
}
