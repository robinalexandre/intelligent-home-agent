import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI
#if os(iOS)
import UIKit
#endif

/// Réglages › Fonctionnalités (hub-api.md §2.5, §2.6): a search, what is still to connect, then
/// every feature in the setup's groups, folded until opened (this device remembers which), each
/// with its own line and one clear state (on, off, to connect, set on this device). A switch
/// holds for every device; the app reads `/about` again right after, so what was turned off
/// leaves the tabs, the sidebar, Aujourd'hui, the widgets and the shortcuts at once.
struct FeaturesSettings: View {
    @Environment(AppModel.self) private var model
    @Environment(Router.self) private var router
    @State private var features: [FeatureState]?
    @State private var restart: FeatureRestart?
    @State private var configuring: Configuring?
    @State private var confirmRestart = false
    /// Ordinateurs: the computers asked to run what the hub signs (API level 7).
    @State private var askingComputers = false
    @State private var toConnect: [ToConnect] = []
    @State private var error: APIError?
    @State private var query = ""
    /// Folded during a search; each new search opens every group it finds in.
    @State private var foldedInSearch: Set<String> = []
    @AppStorage("settings.features.open") private var openStored = ""
    /// "Add to the server" (§2.9): the row being confirmed, then the one whose job is followed.
    @State private var addAsked: FeatureState?
    @State private var serverJob = ServerJobProgress()
    /// The fill sheet opened at launch in the demo (`-SettingsFill 1`), for the screenshots.
    @State private var demoFill: FillRequestItem?

    var body: some View {
        ScrollViewReader { proxy in
            form.onChange(of: serverJob.following) { _, name in
                guard let name else { return }
                withAnimation { proxy.scrollTo(ServerJobRow.id(name), anchor: .center) }
            }
            .task(id: features == nil) {
                guard features != nil, let name = SettingsDemo.scrollOnLaunch(model: model) else { return }
                // After the sheet's presentation: a scroll during it is dropped.
                try? await Task.sleep(for: .milliseconds(1500))
                proxy.scrollTo(ServerJobRow.id(name), anchor: .top)
            }
        }
        .onChange(of: query) { foldedInSearch = [] }
        // An alert, not a confirmation dialog: iOS 26 shows a dialog's Cancel only as a tap outside.
        .alert(
            SettingsCopy.string("settings.features.server_add.confirm"),
            isPresented: Binding(get: { addAsked != nil }, set: { if !$0 { addAsked = nil } }),
            presenting: addAsked
        ) { feature in
            Button(CommonCopy.cancel, role: .cancel) {}
                .accessibilityIdentifier("server-add.cancel")
            Button(SettingsCopy.string("settings.features.server_add.add")) { Task { await addToServer(feature) } }
                .keyboardShortcut(.defaultAction)
                .accessibilityIdentifier("server-add.confirm")
        } message: { feature in
            Text(feature.serverAdd?.confirm ?? "")
        }
        .task(id: serverJob.following) { await followServerJob() }
        .sheet(isPresented: $askingComputers) { HandoffTrustSheet() }
        .sheet(item: $demoFill) { item in PasswordFillSheet(field: item.field) { _ in } }
        .sheet(item: $configuring) { item in
            FeatureConfigureSheet(
                feature: item.feature, turnOnAfterSave: item.turnOn,
                openAccounts: { router.open(.settings(.section(.accounts))) }
            ) { after in
                if let after { replace(with: after) }
                Task { await load() }
            }
        }
        .confirmationDialog(
            SettingsCopy.string("settings.configure.restart.confirm"), isPresented: $confirmRestart, titleVisibility: .visible
        ) {
            Button(SettingsCopy.string("settings.configure.restart")) { Task { await restartServer() } }
            Button(CommonCopy.cancel, role: .cancel) {}
        } message: {
            Text(SettingsCopy.string("settings.configure.restart.message"))
        }
        .task { await load() }
        .refreshable { await load() }
    }

    private var form: some View {
        Form {
            if let error, features == nil {
                Section {
                    if case .notFound = error {
                        SettingsNotice(symbol: "info.circle", tone: .secondary, text: SettingsCopy.string("settings.features.off"))
                    } else {
                        SettingsErrorRow(error: error) { Task { await load() } }
                    }
                }
            } else if features == nil {
                Section { SettingsLoadState(state: Loadable<FeatureList>.empty) {} }
            }
            if model.capabilities.followsRepositories {
                Section {
                    NavigationLink(value: SettingsRoute.repos) {
                        Label {
                            RowText(SettingsCopy.string("settings.features.repos"), detail: SettingsCopy.string("settings.features.repos.detail"))
                        } icon: {
                            Image(systemName: Place.repos.symbol).foregroundStyle(Color.hub.tint)
                        }
                    }
                    .accessibilityIdentifier("feature.repos")
                }
            }
            if let features {
                FeaturesList(
                    features: features, toConnect: toConnect, assistant: model.capabilities.assistantName,
                    query: $query, isOpen: isOpen, isOn: binding, restart: restart,
                    onRestart: { confirmRestart = true },
                    configure: { configuring = Configuring(feature: $0, turnOn: false) },
                    addToServer: { addAsked = $0 }, serverJob: serverJob,
                    computers: model.capabilities.about?.asksComputers == true ? { _ in askingComputers = true } : nil)
            }
        }
    }

    /// Open as this device keeps it; while searching, every group found is open until folded.
    private func isOpen(_ key: String) -> Binding<Bool> {
        let searching = !FeatureSearch.words(query).isEmpty
        return Binding {
            searching ? !foldedInSearch.contains(key) : OpenFeatureGroups(stored: openStored).contains(key)
        } set: { open in
            if searching {
                if open { foldedInSearch.remove(key) } else { foldedInSearch.insert(key) }
            } else {
                var groups = OpenFeatureGroups(stored: openStored)
                if groups.contains(key) != open { groups.toggle(key) }
                openStored = groups.stored
            }
        }
    }

    /// What waits for the server's next start, if anything.
    static func note(_ feature: FeatureState, assistant: String) -> String? {
        switch feature.pendingRestart {
        case .showsAfterRestart: SettingsCopy.string("settings.features.restart.on")
        case .assistantAfterRestart: SettingsCopy.string("settings.features.restart.assistant \(assistant)")
        case .stillUsedUntilRestart: SettingsCopy.string("settings.features.restart.off \(assistant)")
        case nil: nil
        }
    }

    private func binding(_ feature: FeatureState) -> Binding<Bool> {
        Binding(
            get: { features?.first { $0.name == feature.name }?.on ?? feature.on },
            set: { on in
                let current = features?.first { $0.name == feature.name } ?? feature
                // Not set up yet: the sheet first, which turns it on once saved.
                if on && current.needsSetup {
                    configuring = Configuring(feature: current, turnOn: true)
                } else {
                    Task { await turn(current, on: on) }
                }
            }
        )
    }

    private func restartServer() async {
        do {
            _ = try await model.repository.client.send(Routes.Features.restart())
            model.toasts.show(ToastItem(SettingsCopy.string("settings.configure.restarting"), symbol: "arrow.clockwise"))
            restart?.needed = false
        } catch {
            model.toasts.show(ToastItem(FeatureConfigureSheet.message(for: error), symbol: "exclamationmark.triangle.fill"))
        }
    }

    /// Asks root's supervisor for the row's part, once confirmed; its job is then followed.
    private func addToServer(_ feature: FeatureState) async {
        addAsked = nil
        guard let part = feature.serverAdd, feature.canAddToServer else { return }
        do {
            let answer = try await model.repository.client.send(Routes.Features.addServerPart(part))
            serverJob = ServerJobProgress(following: feature.name, job: answer.job)
        } catch {
            model.toasts.show(ToastItem(FeatureConfigureSheet.message(for: error), symbol: "exclamationmark.triangle.fill"))
        }
    }

    /// The followed job read every two seconds until it ends; while the agent starts again the
    /// hub does not answer, which says the server is restarting.
    private func followServerJob() async {
        guard let name = serverJob.following else { return }
        let client = model.repository.client
        while !Task.isCancelled, serverJob.following == name {
            try? await Task.sleep(for: .seconds(2))
            guard !Task.isCancelled else { return }
            do {
                let parts = try await client.send(Routes.Features.serverParts())
                serverJob.job = parts.job
                serverJob.restarting = false
            } catch {
                serverJob.restarting = true
                continue
            }
            guard let job = serverJob.job, job.isFinal else { continue }
            serverJob.following = nil
            serverJob.ended = name
            let label = job.label ?? features?.first { $0.name == name }?.label ?? name
            if job.succeeded {
                model.toasts.show(ToastItem(SettingsCopy.string("settings.features.server_add.done \(label)"), symbol: "checkmark.circle.fill"))
            } else {
                let why = [job.stateLabel, job.reasonText].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: ". ")
                model.toasts.show(ToastItem(why.isEmpty ? SettingsCopy.string("settings.features.server_add.failed") : why, symbol: "exclamationmark.triangle.fill"))
            }
            await model.capabilities.refresh(using: client)
            await load()
        }
    }

    private func load() async {
        let client = model.repository.client
        do {
            let list = try await client.send(Routes.Features.list())
            features = list.features
            restart = list.restart
            error = nil
        } catch {
            self.error = error
            return
        }
        // A hub that predates GET /to-connect answers 404: nothing to show.
        toConnect = (try? await client.send(Routes.Features.toConnect()))?.items ?? []
        if let name = SettingsDemo.configureOnLaunch(model: model), let feature = features?.first(where: { $0.name == name }) {
            configuring = Configuring(feature: feature, turnOn: false)
        }
        if SettingsDemo.fillOnLaunch(model: model), case .sheet(let field) = await PasswordFillStart.check(model) {
            demoFill = FillRequestItem(field: field)
        }
    }

    private func turn(_ feature: FeatureState, on: Bool) async {
        let before = features
        replace(with: { var copy = feature; copy.on = on; return copy }())
        do {
            let after = try await FeatureSwitching.turn(feature.name, on: on, model: model)
            replace(with: after)
            let key: String.LocalizationValue =
                on ? "settings.features.turned_on \(after.label)" : "settings.features.turned_off \(after.label)"
            model.toasts.show(ToastItem(SettingsCopy.string(key), symbol: on ? "checkmark.circle.fill" : "eye.slash"))
        } catch {
            features = before
            model.toasts.show(ToastItem(FeatureSwitching.message(for: error), symbol: "exclamationmark.triangle.fill"))
        }
    }

    private func replace(with feature: FeatureState) {
        features = features?.map { $0.name == feature.name ? feature : $0 }
    }

    /// The sheet open, and whether saving it turns the feature on (opened from its switch).
    struct Configuring: Identifiable {
        let feature: FeatureState
        let turnOn: Bool
        var id: String { feature.name }
    }
}

/// The sections of the list: an intro and a search, what is still to connect, then one section
/// per group of the setup, folded under a heading that says how many it holds and how many are
/// on. Apart from the screen so the snapshots draw it from a fixture.
struct FeaturesList: View {
    let features: [FeatureState]
    let toConnect: [ToConnect]
    let assistant: String
    @Binding var query: String
    /// Whether a group is open (its key; `other` for a feature newer than the app).
    let isOpen: (String) -> Binding<Bool>
    let isOn: (FeatureState) -> Binding<Bool>
    /// What waits for the server's next start (API level 5), and the restart it offers.
    let restart: FeatureRestart?
    let onRestart: @MainActor @Sendable () -> Void
    let configure: (FeatureState) -> Void
    /// "Add to the server" on a row the supervisor may complete (§2.9), and the job followed.
    let addToServer: (FeatureState) -> Void
    let serverJob: ServerJobProgress
    /// The computers asked to run what the hub signs, on the signing feature (API level 7).
    let computers: ((FeatureState) -> Void)?

    init(
        features: [FeatureState], toConnect: [ToConnect], assistant: String, query: Binding<String> = .constant(""),
        isOpen: @escaping (String) -> Binding<Bool> = { _ in .constant(true) },
        isOn: @escaping (FeatureState) -> Binding<Bool>, restart: FeatureRestart? = nil,
        onRestart: @escaping @MainActor @Sendable () -> Void = {}, configure: @escaping (FeatureState) -> Void = { _ in },
        addToServer: @escaping (FeatureState) -> Void = { _ in }, serverJob: ServerJobProgress = ServerJobProgress(),
        computers: ((FeatureState) -> Void)? = nil
    ) {
        self.addToServer = addToServer
        self.serverJob = serverJob
        self.computers = computers
        self.restart = restart
        self.onRestart = onRestart
        self.configure = configure
        self.features = features
        self.toConnect = toConnect
        self.assistant = assistant
        self._query = query
        self.isOpen = isOpen
        self.isOn = isOn
    }

    var body: some View {
        let all = FeatureList(features: features).grouped(other: SettingsCopy.string("settings.features.other"))
        let groups = FeatureSearch.filter(all, query)
        let waiting = FeatureSearch.filter(toConnect, query)
        let searching = !FeatureSearch.words(query).isEmpty
        let fills = features.contains { $0.name == PasswordVault.fillFeature && $0.on && $0.served }
        Section {
            Text(SettingsCopy.string("settings.features.intro"))
                .font(.hub.footnote)
                .foregroundStyle(.secondary)
                .listRowBackground(Color.clear)
            FeatureSearchField(query: $query)
        }
        if restart?.needed == true {
            Section {
                SettingsNotice(
                    symbol: "clock.arrow.circlepath", tone: .secondary,
                    text: SettingsCopy.string("settings.configure.restart_banner"),
                    action: restart?.available == true ? (title: SettingsCopy.string("settings.configure.restart"), perform: onRestart) : nil)
                .accessibilityIdentifier("features.restart")
            }
        }
        if searching && groups.isEmpty && waiting.isEmpty {
            Section {
                ContentUnavailableView.search(text: query.trimmingCharacters(in: .whitespaces))
            }
        }
        if !waiting.isEmpty {
            Section {
                ForEach(waiting) { item in
                    ToConnectRow(item: item)
                }
            } header: {
                Text(FeaturesList.toConnectTitle(waiting.count))
            } footer: {
                SettingsFooter(SettingsCopy.string("settings.features.to_connect.footer"))
            }
        }
        ForEach(groups) { group in
            let key = group.key.isEmpty ? "other" : group.key
            let open = isOpen(key)
            Section {
                if open.wrappedValue || group.label == nil {
                    ForEach(group.features) { feature in
                        FeatureRow(
                            feature: feature, assistant: assistant, isOn: isOn(feature),
                            configure: feature.hasConfigure ? { configure(feature) } : nil,
                            addToServer: feature.canAddToServer ? { addToServer(feature) } : nil,
                            serverJob: serverJob.shown(for: feature.name),
                            computers: feature.asksComputers ? computers.map { open in { open(feature) } } : nil,
                            fills: fills)
                        .id(ServerJobRow.id(feature.name))
                    }
                }
            } header: {
                if let label = group.label { FeatureGroupHeader(key: key, label: label, counts: group.counts, isOpen: open) }
            } footer: {
                if group.id == groups.last?.id && !searching && (open.wrappedValue || group.label == nil) {
                    SettingsFooter(SettingsCopy.string("settings.features.footer"))
                }
            }
        }
    }

    /// « 6 fonctions, 2 activées ».
    static func countText(total: Int, on: Int) -> String {
        let features =
            total > 1
            ? SettingsCopy.string("settings.features.count.other \(total)")
            : SettingsCopy.string("settings.features.count.one \(total)")
        let turnedOn =
            on > 1
            ? SettingsCopy.string("settings.features.on_count.other \(on)")
            : SettingsCopy.string("settings.features.on_count.one \(on)")
        return "\(features), \(turnedOn)"
    }

    /// « 1 chose à connecter », « 3 choses à connecter ».
    static func toConnectTitle(_ count: Int) -> String {
        count > 1
            ? SettingsCopy.string("settings.features.to_connect.other \(count)")
            : SettingsCopy.string("settings.features.to_connect.one \(count)")
    }

    /// The state a row shows, in words.
    static func stateText(_ kind: FeatureState.Kind) -> String {
        switch kind {
        case .on: SettingsCopy.string("settings.features.state.on")
        case .off: SettingsCopy.string("settings.features.state.off")
        case .toConnect: SettingsCopy.string("settings.features.state.to_connect")
        case .onEachDevice:
            #if os(macOS)
                SettingsCopy.string("settings.features.state.this_mac")
            #elseif os(iOS)
                UIDevice.current.userInterfaceIdiom == .pad
                    ? SettingsCopy.string("settings.features.state.this_ipad")
                    : SettingsCopy.string("settings.features.state.this_phone")
            #else
                SettingsCopy.string("settings.features.state.this_phone")
            #endif
        }
    }
}

/// The search of the list, in the list itself so it reads the same on iPhone, iPad and Mac.
private struct FeatureSearchField: View {
    @Binding var query: String

    var body: some View {
        HStack(spacing: Spacing.s) {
            Image(systemName: "magnifyingglass").foregroundStyle(.secondary).accessibilityHidden(true)
            // A prompt and no label: a Mac form would set a label apart and push the text right.
            TextField(
                SettingsCopy.string("settings.features.search"), text: $query,
                prompt: Text(SettingsCopy.string("settings.features.search"))
            )
                .labelsHidden()
                .multilineTextAlignment(.leading)
                .textFieldStyle(.plain)
                .accessibilityIdentifier("features.search")
                .autocorrectionDisabled()
                #if os(iOS)
                    .textInputAutocapitalization(.never)
                    .submitLabel(.search)
                #endif
                .onKeyPress(.escape) {
                    guard !query.isEmpty else { return .ignored }
                    query = ""
                    return .handled
                }
            if !query.isEmpty {
                Button {
                    query = ""
                } label: {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                }
                .buttonStyle(.borderless)
                .accessibilityLabel(SettingsCopy.string("settings.features.search.clear"))
            }
        }
    }
}

/// A group's heading: a button that folds or opens it, with its name, how many it holds and how
/// many are on.
private struct FeatureGroupHeader: View {
    let key: String
    let label: String
    let counts: (total: Int, on: Int)
    @Binding var isOpen: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Button {
            withAnimation(HubMotion.adapted(HubMotion.spring, reduceMotion: reduceMotion)) { isOpen.toggle() }
        } label: {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                Image(systemName: "chevron.down")
                    .font(.caption.weight(.bold))
                    .rotationEffect(.degrees(isOpen ? 0 : -90))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(label)
                        #if os(macOS)
                            // The Mac draws the headings of a grouped form unevenly; one weight for all.
                            .font(.headline)
                            .foregroundStyle(.primary)
                        #endif
                    Text(FeaturesList.countText(total: counts.total, on: counts.on))
                        .font(.hub.footnote)
                        .textCase(nil)
                        .foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("feature-group.\(key)")
        .accessibilityValue(
            SettingsCopy.string(isOpen ? "settings.features.group.expanded" : "settings.features.group.collapsed"))
        .accessibilityAddTraits(.isHeader)
    }
}

/// One thing chosen at setup and not connected yet: its name, its group, its guide.
private struct ToConnectRow: View {
    let item: ToConnect

    var body: some View {
        HStack(spacing: Spacing.m) {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(item.label)
                Text(item.groupLabel).font(.hub.footnote).foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            GuideLink(doc: item.doc, label: item.label)
        }
        .accessibilityIdentifier("to-connect.\(item.key)")
    }
}

private struct GuideLink: View {
    let doc: String?
    let label: String

    var body: some View {
        if let url = FeatureDocs.url(doc) {
            Link(SettingsCopy.string("settings.features.guide"), destination: url)
                .font(.hub.footnote.weight(.semibold))
                .buttonStyle(.borderless)
                .accessibilityLabel(SettingsCopy.string("settings.features.guide_for \(label)"))
        }
    }
}

/// One row of the list: a name, its lines, `actions` under them (a guide; a "Configure" later)
/// and a `trailing` control at the end (a switch, a state).
struct FeatureRowLayout<Trailing: View, Actions: View>: View {
    let title: String
    var summary: String?
    var details: [String] = []
    /// Details said as waiting (still to connect).
    var pending = false
    @ViewBuilder var trailing: Trailing
    @ViewBuilder var actions: Actions

    var body: some View {
        HStack(spacing: Spacing.m) {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(title)
                if let summary {
                    Text(summary).font(.hub.footnote).foregroundStyle(.secondary)
                }
                ForEach(details, id: \.self) { line in
                    Text(line)
                        .font(.hub.footnote)
                        .foregroundStyle(pending ? Color.hub.statusPendingText : .secondary)
                }
                actions
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            trailing
        }
    }
}

/// A feature: its name, what it does, and its state. A switch where the app may change it; the
/// notification settings for push; what is missing and its guide when it is still to connect.
struct FeatureRow: View {
    let feature: FeatureState
    let assistant: String
    let isOn: Binding<Bool>
    /// Its Configure sheet, when the hub describes one.
    var configure: (() -> Void)?
    /// "Add to the server", when root's supervisor may add what it lacks (§2.9).
    var addToServer: (() -> Void)?
    /// Its part being added on the server, or how that ended.
    var serverJob: ServerJobProgress?
    /// Ordinateurs, on the signing feature: ask a computer, never approve.
    var computers: (() -> Void)?
    /// The hub serves the fill sheet: the remote browser's row offers it.
    var fills = false

    /// The remote browser running: its row opens its page and the fill sheet.
    private var browserRunning: Bool {
        feature.name == "browser" && feature.on && feature.served
    }

    var body: some View {
        if feature.kind == .onEachDevice {
            NavigationLink(value: SettingsRoute.section(.notifications)) { content }
                .accessibilityIdentifier("feature.\(feature.name)")
        } else {
            VStack(alignment: .leading, spacing: Spacing.s) {
                content.accessibilityIdentifier("feature.\(feature.name)")
                if let serverJob {
                    ServerJobRow(progress: serverJob)
                        .accessibilityIdentifier("server-job.\(feature.name)")
                }
            }
        }
    }

    private var content: some View {
        FeatureRowLayout(
            title: feature.label, summary: feature.summary, details: details,
            pending: feature.kind == .toConnect
        ) {
            trailing
        } actions: {
            if let addToServer, serverJob == nil {
                Button(SettingsCopy.string("settings.features.server_add"), action: addToServer)
                    .font(.hub.footnote.weight(.semibold))
                    .buttonStyle(.borderless)
                    .accessibilityLabel(SettingsCopy.string("settings.features.server_add_for \(feature.label)"))
                    .accessibilityIdentifier("server-add.\(feature.name)")
            }
            if let configure {
                Button(SettingsCopy.string("settings.features.configure"), action: configure)
                    .font(.hub.footnote.weight(.semibold))
                    .buttonStyle(.borderless)
                    .accessibilityLabel(SettingsCopy.string("settings.features.configure_for \(feature.label)"))
                    .accessibilityIdentifier("configure.\(feature.name)")
            } else if feature.kind == .toConnect {
                GuideLink(doc: feature.doc, label: feature.label)
            }
            if let computers {
                Button(SettingsCopy.string("settings.computers"), action: computers)
                    .font(.hub.footnote.weight(.semibold))
                    .buttonStyle(.borderless)
                    .accessibilityIdentifier("computers.\(feature.name)")
            }
            if browserRunning {
                BrowserRowActions(fills: fills)
            }
        }
    }

    private var details: [String] {
        var lines: [String] = []
        switch feature.kind {
        case .toConnect: if let needed = feature.neededLine { lines.append(needed) }
        case .onEachDevice: lines.append(SettingsCopy.string("settings.features.per_device.open"))
        case .on, .off:
            if let notInApp = feature.notInApp, !feature.hasSwitch {
                lines.append(notInApp)
            } else if feature.setOnServerOnly {
                lines.append(SettingsCopy.string("settings.features.server_only"))
            }
        }
        if let note = FeaturesSettings.note(feature, assistant: assistant) { lines.append(note) }
        return lines
    }

    @ViewBuilder private var trailing: some View {
        let state = FeaturesList.stateText(feature.kind)
        if feature.hasSwitch {
            HStack(spacing: Spacing.s) {
                Text(state).font(.hub.footnote).foregroundStyle(.secondary).accessibilityHidden(true)
                Toggle(feature.label, isOn: isOn)
                    .labelsHidden()
                    .toggleStyle(.switch)
            }
        } else {
            Chip(state, tone: tone, size: .small)
        }
    }

    private var tone: Chip.Tone {
        switch feature.kind {
        case .on: .status(.ready)
        case .toConnect: .status(.waiting)
        case .off, .onEachDevice: .neutral
        }
    }
}

/// The part root's supervisor is adding for a row (§2.9): the row followed, the last job read,
/// and whether the hub answers (it does not while the agent starts again). Once it ended, how
/// stays said under that row while the screen is open.
struct ServerJobProgress: Hashable {
    var following: String?
    var job: ServerJob?
    var restarting = false
    var ended: String?

    init(following: String? = nil, job: ServerJob? = nil) {
        self.following = following
        self.job = job
    }

    /// What the row of `name` shows, if anything.
    func shown(for name: String) -> ServerJobProgress? {
        following == name || ended == name ? self : nil
    }
}

/// Under the row: "On the server", the step in the hub's words and how far it went; once it
/// failed, why.
struct ServerJobRow: View {
    let progress: ServerJobProgress

    /// The row the screen scrolls to once a part of `name` is asked for.
    static func id(_ name: String) -> String { "server-job.\(name)" }

    var body: some View {
        let job = progress.job
        let failed = job?.isFinal == true && job?.succeeded == false
        let text =
            progress.restarting && job?.isFinal != true
            ? SettingsCopy.string("settings.features.server_add.restarting")
            : (job?.stateLabel).flatMap { $0.isEmpty ? nil : $0 } ?? SettingsCopy.string("settings.features.server_add.restarting")
        VStack(alignment: .leading, spacing: Spacing.xxs) {
            HStack(spacing: Spacing.s) {
                Text(SettingsCopy.string("settings.features.server_add.progress"))
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
                Text(text)
                    .font(.hub.footnote.weight(.semibold))
                    .foregroundStyle(failed ? Color.hub.statusPendingText : .primary)
            }
            if job?.isFinal != true {
                ProgressView(value: job?.progress ?? 0)
                    .accessibilityLabel(text)
            }
            if failed, let reason = job?.reasonText, !reason.isEmpty {
                Text(reason).font(.hub.footnote).foregroundStyle(.secondary)
            }
        }
        .padding(Spacing.m)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: Radius.control, style: .continuous))
        .padding(.top, Spacing.xs)
        .padding(.bottom, Spacing.s)
        .accessibilityElement(children: .combine)
    }
}

extension FeatureState {
    /// The signing feature, on: its computers can be asked (hub-api.md §6.2).
    var asksComputers: Bool { name == "handoff_signing" && on }
}

/// A switch of a feature, from Réglages or from the "turned off" screen: the hub first, then
/// `/about` again so the whole app follows.
@MainActor
enum FeatureSwitching {
    static func turn(_ name: String, on: Bool, model: AppModel) async throws(APIError) -> FeatureState {
        let answer = try await model.repository.client.send(Routes.Features.turn(name, on: on))
        await model.capabilities.refresh(using: model.repository.client)
        return answer.feature
    }

    static func message(for error: APIError) -> String {
        if case .server(_, "not_set_up", _) = error { return SettingsCopy.string("settings.features.not_set_up") }
        if case .notFound = error { return SettingsCopy.string("settings.features.off") }
        return ErrorCopy.message(for: error.settingsErrorCase())
    }
}

/// A screen of a feature turned off on the hub: a deep link, a notification, an intent or an
/// old bookmark lands here rather than on a screen failing on every call, with "Rallumer" when
/// the app may turn it on.
struct FeatureOffView: View {
    let feature: HubFeature
    @Environment(AppModel.self) private var model
    @Environment(Router.self) private var router
    @State private var state: FeatureState?
    @State private var working = false

    var body: some View {
        ContentUnavailableView {
            Label {
                Text(state.map { SettingsCopy.string("settings.feature_off.title \($0.label)") }
                    ?? SettingsCopy.string("settings.feature_off.title_unknown"))
            } icon: {
                Image(systemName: "eye.slash")
            }
        } description: {
            Text(
                state?.switchable == true
                    ? SettingsCopy.string("settings.feature_off.switchable")
                    : state?.missing ?? SettingsCopy.string("settings.features.server_fallback"))
        } actions: {
            if state?.switchable == true {
                Button(SettingsCopy.string("settings.feature_off.turn_on")) { Task { await turnOn() } }
                    .buttonStyle(.borderedProminent)
                    .disabled(working)
            }
            Button(SettingsCopy.string("settings.feature_off.all")) {
                router.open(.settings(.section(.features)))
            }
        }
        .task(id: feature) {
            let list = try? await model.repository.client.send(Routes.Features.list())
            state = list?.features.first { $0.feature == feature }
        }
    }

    private func turnOn() async {
        guard let state else { return }
        working = true
        defer { working = false }
        do {
            let after = try await FeatureSwitching.turn(state.name, on: true, model: model)
            if after.pendingRestart == .showsAfterRestart {
                model.toasts.show(ToastItem(SettingsCopy.string("settings.features.restart.on"), symbol: "clock"))
            }
        } catch {
            model.toasts.show(ToastItem(FeatureSwitching.message(for: error), symbol: "exclamationmark.triangle.fill"))
        }
    }
}
