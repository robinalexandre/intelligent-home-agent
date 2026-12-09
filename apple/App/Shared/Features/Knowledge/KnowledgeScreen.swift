import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI

/// Savoir (DESIGN §7.12.3). iPhone and the folded Duo: Carte or Liste full-bleed, the fiche in
/// a sheet (peek, medium, large). Two panes (the open Duo in landscape, `ArrangementView`): Carte
/// or Liste leading with the scope bar, the fiche or "Groupes" trailing. Mac: Liste column, Carte, and the fiche in the inspector. The camera, the
/// selection and the filters live above the layouts, so folding keeps them.
///
/// "Plein écran" puts Carte over the whole display: a cover on iPhone, which hides the panes,
/// the bars and the tab bar without changing what the arrangement measures; on the Mac the
/// Liste column and the inspector step aside, the inspector coming back for a selected fiche.
struct KnowledgeScreen: View {
    let presetSpace: Space?

    @Environment(KnowledgeStore.self) private var store
    @Environment(AppModel.self) private var app
    @Environment(ToastCenter.self) private var toasts
    @Environment(\.accessibilityVoiceOverEnabled) private var voiceOver
    @Environment(\.accessibilitySwitchControlEnabled) private var switchControl
    @Environment(\.paneContext) private var paneContext
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(Router.self) private var router

    @State private var camera = MapCamera()
    @State private var fullScreen = KnowledgeFullScreen.off
    /// The full-screen map's own camera, while it is up.
    @State private var coverCamera: MapCamera?
    @State private var coverAppeared = false
    @State private var showsFilters = false
    @State private var detent: SheetDetent = .peek
    @State private var showsHitsOnMap = false
    @State private var showsInspector = true
    @State private var isSplit = false
    @State private var didStart = false
    /// The peek shows the type, the title on two lines and "2 liens · 1 proche": it grows with
    /// the text size.
    @ScaledMetric(relativeTo: .body) private var peekHeight: CGFloat = MapMetrics.peekDetent

    enum SheetDetent: Hashable {
        case peek, medium, large
    }

    var body: some View {
        content
            .task { await start() }
            .onChange(of: voiceOver || switchControl, initial: true) { _, assisted in store.isAssistive = assisted }
            .onChange(of: store.lastUpdate) { _, update in
                guard let update else { return }
                toasts.show(ToastItem(KnowledgeCopy.updated(newNotes: update.newNotes), symbol: KnowledgeSymbols.section, duration: 3))
            }
            .onChange(of: store.goneNote) { _, gone in
                guard gone != nil else { return }
                toasts.show(ToastItem(KnowledgeCopy.key("knowledge.state.gone"), symbol: "questionmark.folder", duration: 4))
            }
            .onChange(of: store.selection) { _, selection in
                if selection != nil, store.isSearching { showsHitsOnMap = true }
                if selection == nil { detent = .peek }
            }
            .onChange(of: store.searchText) { _, text in
                if text.isEmpty { showsHitsOnMap = false }
            }
            .onChange(of: store.sheetRequest) { _, request in
                guard let request else { return }
                detent = request == .large ? .large : .medium
                store.sheetRequest = nil
            }
            .onChange(of: store.viewMode) { _, mode in
                if mode == .list { leaveFullScreen() }
            }
            .onAppear { router.isKnowledgeOnScreen = true }
            .onDisappear { router.isKnowledgeOnScreen = false }
            .onChange(of: router.pendingNote, initial: true) { _, _ in showPendingNote() }
            #if os(macOS)
            .onChange(of: app.scope, initial: true) { _, scope in store.filter.scope = scope }
            .onExitCommand { escape() }
            #else
            .onChange(of: isSplit || besideCompanion, initial: true) { _, two in router.knowledgeHasTwoPanes = two }
            .onChange(of: routerPlace) { _, _ in leaveFullScreen() }
            #endif
    }

    /// The title, the search field and the toolbar, on whichever bar holds them: the screen's
    /// own, or the leading pane's when there are two.
    private func chrome(_ view: some View) -> some View {
        @Bindable var store = store
        return view
            .navigationTitle(KnowledgeCopy.title)
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            #if os(iOS)
            .searchable(text: $store.searchText, prompt: Text(searchPrompt))
            // Beside the fiche the field folds into a toolbar button, so it never lies over the
            // trailing pane.
            .searchToolbarBehavior(isSplit ? .minimize : .automatic)
            .onSubmit(of: .search) { submitSearch() }
            #else
            // The window's toolbar holds the shell's search field, and a window takes one only.
            .safeAreaInset(edge: .top, spacing: 0) {
                TextField(searchPrompt, text: $store.searchText)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit { submitSearch() }
                    .padding(.horizontal, Spacing.m)
                    .padding(.vertical, Spacing.s)
                    .frame(maxWidth: 420, alignment: .leading)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(.bar)
            }
            #endif
            .toolbar { toolbar }
    }

    private var searchPrompt: String {
        #if os(macOS)
        KnowledgeCopy.key("knowledge.search.prompt.mac")
        #else
        KnowledgeCopy.key("knowledge.search.prompt")
        #endif
    }

    // MARK: States

    @ViewBuilder
    private var content: some View {
        if let graph = store.graph {
            if graph.isEmpty {
                chrome(EmptyState(KnowledgeCopy.key("knowledge.state.empty"), symbol: KnowledgeSymbols.section, placement: .center))
            } else {
                layout(graph)
            }
        } else if case .failed(let error, _) = store.state {
            chrome(failure(error))
        } else {
            chrome(loading)
        }
    }

    @ViewBuilder
    private var banner: some View {
        if case .failed(let error, let last) = store.state, last != nil, error.isConnectivity {
            SourceBanner.offline(dataFrom: store.dataDate ?? .now)
        } else if let freshness = store.freshness,
            let stale = SourceBanner.stale(freshness, retry: { Task { await store.requestRefresh() } })
        {
            stale
        }
    }

    @ViewBuilder
    private func failure(_ error: APIError) -> some View {
        let retry: @MainActor () -> Void = { Task { await store.refresh() } }
        if error == .notFound {
            EmptyState(KnowledgeCopy.key("knowledge.state.disabled"), symbol: KnowledgeSymbols.section, placement: .center)
        } else if error.isConnectivity {
            EmptyState.offline(retry: retry)
        } else {
            EmptyState(
                KnowledgeCopy.key("knowledge.state.unavailable"), symbol: "icloud.slash", placement: .center,
                actionTitle: CommonCopy.retry, actionSymbol: "arrow.clockwise", action: retry)
        }
    }

    /// First load with no cache: skeleton rows in Liste, `map.bg` and one caption on the map.
    @ViewBuilder
    private var loading: some View {
        #if os(macOS)
        HStack(spacing: 0) {
            skeletonList.frame(width: MapMetrics.listColumn)
            Divider()
            MapCaption(KnowledgeCopy.key("knowledge.state.preparing"))
        }
        #else
        if store.viewMode == .list {
            skeletonList
        } else {
            MapCaption(KnowledgeCopy.key("knowledge.state.preparing"))
        }
        #endif
    }

    private var skeletonList: some View {
        List {
            ForEach(0..<9, id: \.self) { SkeletonRow(seed: $0) }
        }
        .accessibilityLabel(KnowledgeCopy.key("knowledge.state.preparing"))
    }

    // MARK: Layouts

    @ViewBuilder
    private func layout(_ graph: KnowledgeGraph) -> some View {
        #if os(macOS)
        chrome(
            VStack(spacing: 0) {
                banner
                HStack(spacing: 0) {
                    if !fullScreen.isOn {
                        NoteListView(graph: graph, isColumn: true)
                            .frame(width: MapMetrics.listColumn)
                            .transition(.move(edge: .leading).combined(with: .opacity))
                        Divider()
                    }
                    mapPane(graph, bottomInset: 0)
                }
                .inspector(isPresented: inspectorBinding) {
                    trailing(graph)
                        .inspectorColumnWidth(min: MapMetrics.paneMinimum - 40, ideal: MapMetrics.inspectorWidth, max: 640)
                }
            }
        )
        #else
        chrome(
            Group {
                if besideCompanion {
                    primary(graph)
                } else if #available(iOS 27.1, *) {
                    ArrangementView {
                        primary(graph)
                            .background { SplitProbe(isSplit: $isSplit) }
                            .splitArrangementLayoutRatio(0.56)
                            .splitArrangementLayoutSize(minWidth: MapMetrics.paneMinimum)
                    } secondary: {
                        trailing(graph)
                    }
                    .arrangementViewStyle(.split.axes(.horizontal))
                } else {
                    primary(graph)
                }
            }
        )
        .sheet(isPresented: sheetBinding, onDismiss: sheetDismissed) {
            KnowledgeFicheSheet(detent: $detent, peekHeight: peekHeight)
        }
        .sheet(isPresented: $showsFilters) { filtersSheet(graph) }
        .fullScreenCover(isPresented: coverBinding, onDismiss: coverDismissed) {
            if let coverCamera {
                KnowledgeFullScreenMap(
                    graph: graph, camera: coverCamera, detent: $detent, peekHeight: peekHeight,
                    appeared: { coverAppeared = true }, exit: { leaveFullScreen() })
            }
        }
        #endif
    }

    #if os(iOS)
    /// Carte or Liste with the banner and the scope bar, which stays over this pane only.
    @ViewBuilder
    private func primary(_ graph: KnowledgeGraph) -> some View {
        GeometryReader { proxy in
            VStack(spacing: 0) {
                // At accessibility sizes the banner moves into the filters sheet, so the map
                // keeps the screen.
                if !typeSize.isAccessibilitySize { banner }
                leading(graph, bottomInset: isSplit || besideCompanion ? 0 : sheetCover(height: proxy.size.height))
            }
        }
        .safeAreaInset(edge: .top, spacing: 0) { scopeBar }
    }
    #endif

    /// How much of the map the fiche sheet hides, so the buttons and the camera's target stay
    /// in the part that shows.
    private func sheetCover(height: CGFloat) -> CGFloat {
        guard store.selection != nil, !(store.isSearching && !showsHitsOnMap) else { return 0 }
        return detent == .peek ? peekHeight : height / 2
    }

    @ViewBuilder
    private func leading(_ graph: KnowledgeGraph, bottomInset: CGFloat) -> some View {
        if store.isSearching && !showsHitsOnMap {
            KnowledgeSearchResults(graph: graph) {
                showsHitsOnMap = true
                store.viewMode = .map
                store.frameHits()
            }
        } else if store.viewMode == .list {
            NoteListView(graph: graph)
        } else {
            mapPane(graph, bottomInset: bottomInset)
        }
    }

    private func mapPane(_ graph: KnowledgeGraph, bottomInset: CGFloat) -> some View {
        KnowledgeMapPane(
            graph: graph, camera: camera, bottomInset: bottomInset, fullScreen: fullScreenToggle,
            isActive: fullScreen != .on && fullScreen != .closing
        ) { id in
            store.select(id, moveCamera: false)
            #if os(macOS)
            showsInspector = true
            #else
            detent = .large
            #endif
        }
    }

    // MARK: Full screen

    private var fullScreenToggle: MapControls.FullScreen {
        #if os(macOS)
        MapControls.FullScreen(
            isOn: fullScreen.isOn, enter: KnowledgeCopy.key("knowledge.map.expand"),
            exit: KnowledgeCopy.key("knowledge.map.expand.exit")
        ) {
            if fullScreen.isOn { leaveFullScreen() } else { enterFullScreen() }
        }
        #else
        MapControls.FullScreen(
            isOn: false, enter: KnowledgeCopy.key("knowledge.map.full_screen"),
            exit: KnowledgeCopy.key("knowledge.map.full_screen.exit"), toggle: enterFullScreen)
        #endif
    }

    #if os(macOS)
    private func enterFullScreen() {
        withAnimation(HubMotion.adapted(.easeInOut(duration: 0.25), reduceMotion: reduceMotion)) { fullScreen = .on }
    }

    private func leaveFullScreen() {
        guard fullScreen.isOn else { return }
        withAnimation(HubMotion.adapted(.easeInOut(duration: 0.25), reduceMotion: reduceMotion)) { fullScreen = .off }
    }

    /// In full screen the inspector is the selected fiche's only: it shows while one is selected.
    private var isInspectorShown: Bool {
        fullScreen.isOn ? store.selection != nil : showsInspector
    }

    private var inspectorBinding: Binding<Bool> {
        Binding { isInspectorShown } set: { shown in
            if fullScreen.isOn {
                if !shown { store.select(nil, moveCamera: false) }
            } else {
                showsInspector = shown
            }
        }
    }

    /// The inspector's own toggle brings the Liste column back with it.
    private func toggleInspector() {
        let shows = !isInspectorShown
        leaveFullScreen()
        showsInspector = shows
    }
    #else
    /// The cover comes up at once, without the system's slide: the map fades in over the panes
    /// itself. With the fiche sheet up, the sheet goes down first.
    private func enterFullScreen() {
        guard fullScreen == .off, store.graph != nil else { return }
        coverCamera = camera.isPlaced ? MapCamera(placedAt: camera.pose(at: .now)) : MapCamera()
        if sheetBinding.wrappedValue {
            fullScreen = .waitingForSheet
            Task { @MainActor in
                // In case the sheet's dismissal callback never comes.
                try? await Task.sleep(for: .milliseconds(700))
                showCover()
            }
        } else {
            showCover()
        }
    }

    private func showCover() {
        guard fullScreen == .waitingForSheet || fullScreen == .off, coverCamera != nil else { return }
        coverAppeared = false
        instantly { fullScreen = .on }
        Task { @MainActor in
            // A cover asked for while the screen is still moving (a push in progress) is dropped
            // without a word: back to the panes rather than a screen with no map that answers.
            try? await Task.sleep(for: .seconds(1))
            if fullScreen == .on, !coverAppeared {
                fullScreen = .off
                coverCamera = nil
            }
        }
    }

    private func sheetDismissed() {
        if fullScreen == .waitingForSheet { showCover() }
    }

    /// Back to the panes, at the pose the full-screen map left.
    private func leaveFullScreen() {
        switch fullScreen {
        case .off, .closing:
            return
        case .waitingForSheet:
            fullScreen = .off
            coverCamera = nil
        case .on:
            if let coverCamera, coverCamera.isPlaced { camera.take(coverCamera.pose(at: .now)) }
            instantly { fullScreen = .closing }
        }
    }

    private func coverDismissed() {
        fullScreen = .off
        coverCamera = nil
    }

    private var coverBinding: Binding<Bool> {
        Binding { fullScreen == .on } set: { shown in
            if !shown { leaveFullScreen() }
        }
    }

    private func instantly(_ change: () -> Void) {
        var transaction = Transaction()
        transaction.disablesAnimations = true
        withTransaction(transaction, change)
    }

    /// What the router shows; any change while the map is in full screen means the screen is
    /// left or covered, so full screen ends.
    private var routerPlace: [AnyHashable] {
        [router.tab, router.stack, router.sheet, router.cover]
    }
    #endif

    /// The fiche, or "Groupes" when nothing is selected: the trailing pane and the Mac inspector.
    private func trailing(_ graph: KnowledgeGraph) -> some View {
        KnowledgeTrailing(graph: graph)
    }

    #if os(iOS)
    /// Savoir sits in the shell's list pane with its groups or fiche beside it
    /// (`KnowledgeCompanionPane`): no split of its own and no fiche sheet then.
    private var besideCompanion: Bool { paneContext.isSplit }
    #endif

    /// A fiche asked for by a link (`Router.pendingNote`): selected, its sheet up halfway, or
    /// the Mac's inspector shown.
    private func showPendingNote() {
        guard let id = router.pendingNote else { return }
        router.pendingNote = nil
        Task {
            if store.graph == nil { await store.refresh() }
            store.select(id)
            #if os(macOS)
            showsInspector = true
            #else
            detent = .medium
            #endif
        }
    }

    #if os(iOS)
    private var scopeBar: some View {
        Picker(KnowledgeCopy.key("knowledge.filter.space"), selection: scopeBinding) {
            ForEach(ScopeKind.allCases, id: \.self) { Text($0.name).tag($0) }
        }
        .pickerStyle(.segmented)
        .labelsHidden()
        .padding(.horizontal, Spacing.screenMargin)
        .padding(.bottom, Spacing.s)
        .frame(maxWidth: 420)
        .frame(maxWidth: .infinity)
        .background(.bar)
    }

    private var sheetBinding: Binding<Bool> {
        Binding {
            store.selection != nil && !isSplit && !besideCompanion && !(store.isSearching && !showsHitsOnMap)
                && fullScreen == .off
        } set: { shown in
            // Unfolding into two panes also takes the sheet away; only a swipe down deselects.
            // The dismissal can come before this view sees the new size, so the two-pane state
            // is read again once the layout settled. Going full screen keeps the selection: the
            // fiche comes back over the full-screen map.
            guard !shown, fullScreen == .off else { return }
            let router = router, store = store
            Task { @MainActor in
                try? await Task.sleep(for: .milliseconds(400))
                if !router.knowledgeHasTwoPanes { store.select(nil, moveCamera: false) }
            }
        }
    }

    private func filtersSheet(_ graph: KnowledgeGraph) -> some View {
        NavigationStack {
            KnowledgeFilters(graph: graph) { showsFilters = false }
                .safeAreaInset(edge: .top, spacing: 0) {
                    if typeSize.isAccessibilitySize { banner.padding(Spacing.screenMargin) }
                }
                .navigationTitle(KnowledgeCopy.key("knowledge.filters"))
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .confirmationAction) {
                        Button(KnowledgeCopy.key("knowledge.filter.done")) { showsFilters = false }
                    }
                }
        }
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
    }
    #endif

    private var scopeBinding: Binding<ScopeKind> {
        Binding { ScopeKind(kbScope: store.filter.scope) } set: { store.filter.scope = $0.kbScope }
    }

    // MARK: Toolbar

    @ToolbarContentBuilder
    private var toolbar: some ToolbarContent {
        ToolbarItemGroup(placement: .primaryAction) {
            if showsSortMenu { sortMenu }
        }
        ToolbarItem(placement: .primaryAction) {
            #if os(iOS)
            filterButton.badge(store.filter.activeCount)
            #else
            filterButton
            #endif
        }
        ToolbarItemGroup(placement: .primaryAction) {
            #if os(iOS)
            viewToggle
            #else
            Button {
                Task { await store.requestRefresh() }
            } label: {
                Label(KnowledgeCopy.key("knowledge.refresh"), systemImage: "arrow.clockwise")
            }
            .keyboardShortcut("r", modifiers: .command)
            Button {
                toggleInspector()
            } label: {
                Label(
                    KnowledgeCopy.key(isInspectorShown ? "knowledge.inspector.hide" : "knowledge.inspector.show"),
                    systemImage: "sidebar.trailing")
            }
            .keyboardShortcut("i", modifiers: [.command, .option])
            #endif
        }
    }

    private var showsSortMenu: Bool {
        #if os(macOS)
        store.graph != nil
        #else
        store.graph != nil && store.viewMode == .list && !store.isSearching
        #endif
    }

    private var sortMenu: some View {
        @Bindable var store = store
        return Menu {
            Picker(KnowledgeCopy.key("knowledge.sort"), selection: $store.sort) {
                ForEach(KBSort.allCases, id: \.self) { Text(KnowledgeCopy.sortWord($0)).tag($0) }
            }
            .pickerStyle(.inline)
        } label: {
            Label(KnowledgeCopy.key("knowledge.sort"), systemImage: "arrow.up.arrow.down")
        }
    }

    private var filterButton: some View {
        let count = store.filter.activeCount
        return Button {
            showsFilters = true
        } label: {
            #if os(iOS)
            Label(KnowledgeCopy.key("knowledge.filters"), systemImage: KnowledgeSymbols.filters)
            #else
            Label(KnowledgeCopy.key("knowledge.filters"), systemImage: count > 0 ? "\(KnowledgeSymbols.filters).circle.fill" : KnowledgeSymbols.filters)
            #endif
        }
        .accessibilityLabel(count > 0 ? KnowledgeCopy.string("knowledge.filters.active \(count)") : KnowledgeCopy.key("knowledge.filters"))
        .disabled(store.graph == nil)
        #if os(macOS)
        .popover(isPresented: $showsFilters, arrowEdge: .bottom) {
            if let graph = store.graph {
                KnowledgeFilters(graph: graph, showsGroups: false)
                    .frame(width: 360, height: 560)
            }
        }
        #endif
    }

    #if os(iOS)
    private var viewToggle: some View {
        let toList = store.viewMode == .map
        return Button {
            store.viewMode = toList ? .list : .map
        } label: {
            Label(
                KnowledgeCopy.key(toList ? "knowledge.view.show_list" : "knowledge.view.show_map"),
                systemImage: toList ? KnowledgeSymbols.list : KnowledgeSymbols.map)
        }
        .contentTransition(.symbolEffect(.replace))
    }
    #endif

    // MARK: Actions

    private func start() async {
        guard !didStart else { return }
        didStart = true
        if let presetSpace { store.filter.scope = presetSpace == .pro ? .pro : .perso }
        let launch = KnowledgeLaunch.current
        if let view = launch.view { store.viewMode = view }
        await store.refresh()
        if let id = launch.select {
            store.select(id)
            if let value = launch.detent { detent = value }
        }
        if let query = launch.search {
            store.searchText = query
            if launch.searchOnMap { showsHitsOnMap = true }
        }
        if launch.filters { showsFilters = true }
        if launch.fullScreen {
            // After the push that opened the screen: a cover asked for during it is dropped.
            try? await Task.sleep(for: .seconds(1.5))
            enterFullScreen()
        }
    }

    private func submitSearch() {
        guard let graph = store.graph, let first = store.localHits.first ?? store.textHits.first.flatMap({ graph.index(of: $0.id) }) else { return }
        showsHitsOnMap = true
        store.select(graph.nodes[first].id)
    }

    private func escape() {
        if store.selection != nil {
            store.select(nil, moveCamera: false)
        } else if !store.searchText.isEmpty {
            store.searchText = ""
        } else {
            leaveFullScreen()
        }
    }
}


/// The fiche of the selected node, or "Groupes" when nothing is selected.
struct KnowledgeTrailing: View {
    let graph: KnowledgeGraph
    @Environment(KnowledgeStore.self) private var store

    var body: some View {
        if let id = store.selection {
            ScrollView {
                NoteDetailView(id: id)
                    .padding(.horizontal, Spacing.screenMargin)
                    .padding(.vertical, Spacing.l)
                    .id(id)
                    .transition(.opacity)
            }
            .animation(.easeInOut(duration: 0.15), value: id)
            .background(Color.hubGroupedBackground)
        } else {
            List {
                KnowledgeGroupsPanel(graph: graph, showsSummary: true)
            }
            #if os(iOS)
            .listStyle(.insetGrouped)
            #endif
        }
    }
}

/// The shell's detail pane beside Savoir on the open Duo in landscape (DESIGN §7.12.3).
struct KnowledgeCompanionPane: View {
    @Environment(KnowledgeStore.self) private var store

    var body: some View {
        if let graph = store.graph, !graph.isEmpty {
            KnowledgeTrailing(graph: graph)
                .navigationTitle(store.selection == nil ? KnowledgeCopy.key("knowledge.filter.groups") : KnowledgeCopy.title)
                #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
                #endif
        } else {
            EmptyState.nothingSelected
        }
    }
}

/// The map area with no map yet: `map.bg` and one caption, no spinner, no fake nodes.
struct MapCaption: View {
    let text: String

    init(_ text: String) {
        self.text = text
    }

    var body: some View {
        Text(text)
            .font(.hub.footnote)
            .foregroundStyle(.secondary)
            .multilineTextAlignment(.center)
            .padding(Spacing.xxl)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Color.hub.mapBackground)
    }
}

/// Launch arguments read in mock mode only, so screenshots can open a given state from the
/// command line (ARCHITECTURE §9.2): `-HubKnowledgeView list`, `-HubKnowledgeSelect <id>`,
/// `-HubKnowledgeDetent peek|medium|large`, `-HubKnowledgeSearch <query>`,
/// `-HubKnowledgeSearchOnMap 1`, `-HubKnowledgeFilters 1`, `-HubKnowledgeFullScreen 1`.
struct KnowledgeLaunch {
    var view: KnowledgeStore.ViewMode?
    var select: String?
    var detent: KnowledgeScreen.SheetDetent?
    var search: String?
    var searchOnMap = false
    var filters = false
    var fullScreen = false

    static var current: KnowledgeLaunch {
        guard ProcessInfo.processInfo.arguments.contains("-HubMock") else { return KnowledgeLaunch() }
        let defaults = UserDefaults.standard
        let detent: KnowledgeScreen.SheetDetent? = switch defaults.string(forKey: "HubKnowledgeDetent") {
        case "large": .large
        case "medium": .medium
        case "peek": .peek
        default: nil
        }
        return KnowledgeLaunch(
            view: defaults.string(forKey: "HubKnowledgeView").flatMap(KnowledgeStore.ViewMode.init(rawValue:)),
            select: defaults.string(forKey: "HubKnowledgeSelect"),
            detent: detent,
            search: defaults.string(forKey: "HubKnowledgeSearch"),
            searchOnMap: defaults.bool(forKey: "HubKnowledgeSearchOnMap"),
            filters: defaults.bool(forKey: "HubKnowledgeFilters"),
            fullScreen: defaults.bool(forKey: "HubKnowledgeFullScreen"))
    }
}
