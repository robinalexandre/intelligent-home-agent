import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Portrait (`hub://portrait`, docs/hub-api.md §21): what the assistant knows of the user today,
/// stable things to correct or forget. A new portrait to read first when a night wrote one,
/// then the portrait adopted, what is kept about the user, and the habits guessed then checked.
/// What a night learned and still waits for an answer lives on Rêves, one row away; the
/// writes the assistant makes without asking live on Autorisations. Every change is a tap of the
/// user's: the assistant's words are shown as plain text and never change by themselves.
struct PortraitScreen: View {
    @Environment(AppModel.self) private var model
    @Environment(HubCapabilities.self) private var capabilities
    @State private var page: PortraitPage?
    @State private var loaded = false
    @State private var error: APIError?
    @State private var notice: String?
    @State private var busy = false
    /// The waiting portrait as the user is reading it: the lines left out and those reworded.
    @State private var dropped: Set<String> = []
    @State private var edits: [String: String] = [:]
    @State private var editing: Editing?
    @State private var forgettingLine: PortraitItem?
    @State private var forgettingFact: MemoryFact?
    @State private var forgettingAll = false
    @State private var refusing = false

    enum Editing: Identifiable, Hashable {
        case waiting(PortraitItem)
        case adopted(PortraitItem)
        case fact(MemoryFact)

        var id: String {
            switch self {
            case .waiting(let item): "w" + item.id
            case .adopted(let item): "a" + item.id
            case .fact(let fact): "f" + fact.id
            }
        }
    }

    private var off: String { NightCopy.string("night.error.off.portrait") }
    private var name: String { capabilities.assistantName }

    var body: some View {
        Form {
            Section {
                NightIntro(text: NightCopy.string("night.portrait.intro \(French.before(.que, name))"))
            }
            if let error {
                Section {
                    NightErrorRow(error: error, off: off) {
                        self.error = nil
                        Task { await load() }
                    }
                }
            }
            if let notice {
                Section { NightNoticeRow(text: notice) }
            }
            if !loaded && error == nil {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
            if let page {
                if let portrait = page.portrait {
                    if let waiting = portrait.waiting { waitingSections(waiting) }
                    adoptedSections(portrait.adopted)
                }
                if let memory = page.memory { memorySection(memory, toKeep: page.toKeep.count) }
                if let guesses = page.guesses { guessesSections(guesses) }
            }
        }
        .settingsForm()
        .navigationTitle(NightCopy.portraitTitle)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .task { await load() }
        .refreshable { await load() }
        .sheet(item: $editing) { target in
            NavigationStack { editor(target) }
            #if os(macOS)
            .frame(minWidth: 420, minHeight: 280)
            #endif
        }
        .confirmationDialog(
            NightCopy.string("night.line.forget.title"), isPresented: isPresent($forgettingLine), titleVisibility: .visible,
            presenting: forgettingLine
        ) { item in
            Button(NightCopy.string("night.line.forget"), role: .destructive) {
                Task { await write(Routes.Portrait.forgetLine(item.id)) }
            }
            Button(CommonCopy.cancel, role: .cancel) {}
        } message: { item in
            Text(NightCopy.string("night.line.forget.message \(item.text)"))
        }
        .confirmationDialog(
            NightCopy.string("night.fact.forget.title"), isPresented: isPresent($forgettingFact), titleVisibility: .visible,
            presenting: forgettingFact
        ) { fact in
            Button(NightCopy.string("night.line.forget"), role: .destructive) {
                Task { await write(Routes.Portrait.forgetFact(fact.id)) }
            }
            Button(CommonCopy.cancel, role: .cancel) {}
        } message: { fact in
            Text(NightCopy.string("night.fact.forget.message \(fact.text)"))
        }
        .confirmationDialog(NightCopy.string("night.adopted.forget.title"), isPresented: $forgettingAll, titleVisibility: .visible) {
            Button(NightCopy.string("night.adopted.forget"), role: .destructive) {
                Task { await write(Routes.Portrait.forgetAdopted()) }
            }
            Button(CommonCopy.cancel, role: .cancel) {}
        } message: {
            Text(NightCopy.string("night.adopted.forget.message"))
        }
        .confirmationDialog(NightCopy.string("night.waiting.drop.title"), isPresented: $refusing, titleVisibility: .visible) {
            Button(NightCopy.string("night.waiting.drop"), role: .destructive) {
                guard let rev = page?.portrait?.waiting?.rev else { return }
                Task { await write(Routes.Portrait.drop(rev: rev)) }
            }
            Button(CommonCopy.cancel, role: .cancel) {}
        } message: {
            Text(NightCopy.string("night.waiting.drop.message"))
        }
    }

    // MARK: The portrait that waits

    @ViewBuilder
    private func waitingSections(_ waiting: WaitingPortrait) -> some View {
        Section {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                if let night = waiting.night {
                    Text(NightCopy.written(night))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                }
                if let moved = waiting.whatMoved {
                    Text(NightCopy.string("night.waiting.moved \(moved)"))
                        .font(.hub.body)
                }
            }
            .padding(.vertical, Spacing.xxs)
        } header: {
            Text(NightCopy.string("night.waiting.header"))
        }
        ForEach(Array(waiting.sections.enumerated()), id: \.offset) { _, section in
            Section {
                ForEach(section.items) { waitingRow($0) }
            } header: {
                if let title = section.title { Text(title) }
            }
        }
        Section {
            HStack(spacing: Spacing.m) {
                Button {
                    Task { await adopt(waiting) }
                } label: {
                    Label(NightCopy.string("night.waiting.adopt"), systemImage: "checkmark.seal")
                }
                .buttonStyle(.borderedProminent)
                .disabled(busy || waiting.sections.flatMap(\.items).allSatisfy { dropped.contains($0.id) })
                Button(role: .destructive) {
                    refusing = true
                } label: {
                    Text(NightCopy.string("night.waiting.drop"))
                }
                .buttonStyle(.bordered)
                .disabled(busy)
                Spacer(minLength: 0)
            }
            if !dropped.isEmpty || !edits.isEmpty {
                Text(NightCopy.string("night.waiting.changes \(dropped.count) \(edits.count)"))
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
            }
        } footer: {
            SettingsFooter(NightCopy.string("night.waiting.footer"))
        }
    }

    private func waitingRow(_ item: PortraitItem) -> some View {
        let kept = !dropped.contains(item.id)
        let text = edits[item.id] ?? item.text
        return HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            Button {
                if kept { dropped.insert(item.id) } else { dropped.remove(item.id) }
            } label: {
                HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                    Image(systemName: kept ? "checkmark.circle.fill" : "circle")
                        .foregroundStyle(kept ? Color.hub.tint : .secondary)
                        .imageScale(.large)
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        Text(text)
                            .font(.hub.rowTitle)
                            .strikethrough(!kept)
                            .foregroundStyle(kept ? .primary : .secondary)
                        if edits[item.id] != nil {
                            Text(NightCopy.string("night.line.reworded"))
                                .font(.hub.footnote)
                                .foregroundStyle(Color.hub.assistantText)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(text)
            .accessibilityValue(NightCopy.string(kept ? "night.line.kept" : "night.line.dropped"))
            .accessibilityAction(named: NightCopy.string("night.line.reword")) { editing = .waiting(item) }
            Button {
                editing = .waiting(item)
            } label: {
                Image(systemName: "pencil")
                    .accessibilityLabel(NightCopy.string("night.line.reword"))
            }
            .buttonStyle(.borderless)
            .disabled(!kept)
        }
    }

    // MARK: The portrait adopted

    @ViewBuilder
    private func adoptedSections(_ adopted: AdoptedPortrait?) -> some View {
        if let adopted {
            ForEach(Array(adopted.sections.enumerated()), id: \.offset) { index, section in
                Section {
                    ForEach(section.items) { adoptedRow($0) }
                } header: {
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        if index == 0 {
                            Text(NightCopy.string("night.adopted.header"))
                            if let since = adopted.since {
                                Text(NightCopy.string("night.adopted.since \(NightCopy.onDay(since))"))
                                    .textCase(nil)
                                    .font(.hub.footnote)
                            }
                        }
                        if let title = section.title { Text(title) }
                    }
                }
            }
            Section {
                Button(role: .destructive) {
                    forgettingAll = true
                } label: {
                    Label(NightCopy.string("night.adopted.forget"), systemImage: "trash")
                }
                .disabled(busy)
            } footer: {
                SettingsFooter(NightCopy.string("night.adopted.footer \(name)"))
            }
        } else {
            Section {
                Text(NightCopy.string("night.adopted.empty \(name)"))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
            } header: {
                Text(NightCopy.string("night.adopted.header"))
            }
        }
    }

    private func adoptedRow(_ item: PortraitItem) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            Text(item.text)
                .font(.hub.rowTitle)
                .frame(maxWidth: .infinity, alignment: .leading)
            lineMenu(item.text) {
                editing = .adopted(item)
            } forget: {
                forgettingLine = item
            }
        }
        .contextMenu {
            Button(NightCopy.string("night.line.reword"), systemImage: "pencil") { editing = .adopted(item) }
            Button(NightCopy.string("night.line.forget"), systemImage: "trash", role: .destructive) { forgettingLine = item }
        }
        .accessibilityElement(children: .combine)
        .accessibilityAction(named: NightCopy.string("night.line.reword")) { editing = .adopted(item) }
        .accessibilityAction(named: NightCopy.string("night.line.forget")) { forgettingLine = item }
    }

    private func lineMenu(_ text: String, reword: @escaping () -> Void, forget: @escaping () -> Void) -> some View {
        Menu {
            Button(NightCopy.string("night.line.reword"), systemImage: "pencil", action: reword)
            Button(NightCopy.string("night.line.forget"), systemImage: "trash", role: .destructive, action: forget)
        } label: {
            Image(systemName: "ellipsis.circle")
                .accessibilityLabel(NightCopy.string("night.line.actions \(text)"))
        }
        .menuStyle(.button)
        .buttonStyle(.borderless)
        .menuIndicator(.hidden)
        .fixedSize()
        .disabled(busy)
    }

    // MARK: What is kept

    /// The facts every answer reads; what the nights learned and that waits for a yes is
    /// answered on Rêves, where each one has its night.
    private func memorySection(_ memory: MemoryFacts, toKeep: Int) -> some View {
        Section {
            if memory.unavailable {
                SettingsNotice(
                    symbol: "exclamationmark.triangle.fill", tone: .hub.statusPending, text: NightCopy.string("night.memory.unavailable"))
            } else if memory.facts.isEmpty {
                Text(NightCopy.string("night.memory.empty"))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
            }
            ForEach(memory.facts) { fact in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                    VStack(alignment: .leading, spacing: Spacing.xxs) {
                        Text(fact.text)
                            .font(.hub.rowTitle)
                        if let dates = NightCopy.factDates(fact) {
                            Text(dates)
                                .font(.hub.footnote)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    lineMenu(fact.text) {
                        editing = .fact(fact)
                    } forget: {
                        forgettingFact = fact
                    }
                }
                .contextMenu {
                    Button(NightCopy.string("night.line.reword"), systemImage: "pencil") { editing = .fact(fact) }
                    Button(NightCopy.string("night.line.forget"), systemImage: "trash", role: .destructive) { forgettingFact = fact }
                }
                .accessibilityElement(children: .combine)
                .accessibilityAction(named: NightCopy.string("night.line.reword")) { editing = .fact(fact) }
                .accessibilityAction(named: NightCopy.string("night.line.forget")) { forgettingFact = fact }
            }
            if toKeep > 0, capabilities.offers(.dreams) {
                NavigationLink(value: Route.settings(.dreams)) {
                    Label(NightCopy.string("night.keep.link \(toKeep)"), systemImage: "moon.stars")
                        .foregroundStyle(Color.hub.assistantText)
                }
            }
        } header: {
            Text(NightCopy.string("night.memory.header"))
        } footer: {
            SettingsFooter(NightCopy.string("night.memory.footer"))
        }
    }

    // MARK: Habits

    @ViewBuilder
    private func guessesSections(_ guesses: Guesses) -> some View {
        Section {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(
                    guesses.checked > 0
                        ? NightCopy.string("night.guesses.record \(guesses.cameTrue) \(guesses.checked) \(guesses.days)")
                        : NightCopy.string("night.guesses.record.none")
                )
                .font(.hub.rowTitle)
                if guesses.sureChecked > 0 {
                    Text(NightCopy.string("night.guesses.sure \(guesses.sureCameTrue) \(guesses.sureChecked)"))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                }
                Label(
                    NightCopy.string(guesses.toldInTheBriefing ? "night.guesses.told" : "night.guesses.silent"),
                    systemImage: guesses.toldInTheBriefing ? "sun.horizon" : "lock"
                )
                .font(.hub.footnote)
                .foregroundStyle(.secondary)
            }
            .accessibilityElement(children: .combine)
        } header: {
            Text(NightCopy.string("night.guesses.header"))
        } footer: {
            if guesses.today.isEmpty && guesses.recent.isEmpty {
                SettingsFooter(NightCopy.string("night.guesses.footer"))
            }
        }
        if !guesses.today.isEmpty {
            Section {
                ForEach(Array(guesses.today.enumerated()), id: \.offset) { _, guess in
                    guessRow(guess, detail: NightCopy.likelihood(guess.confidence), status: nil)
                }
            } header: {
                Text(NightCopy.string("night.guesses.today"))
            } footer: {
                if guesses.recent.isEmpty { SettingsFooter(NightCopy.string("night.guesses.footer")) }
            }
        }
        if !guesses.recent.isEmpty {
            let today = NightCopy.today
            Section {
                ForEach(Array(guesses.recent.enumerated()), id: \.offset) { _, guess in
                    guessRow(guess, detail: guess.day.map { Formatters.dayTitle($0, today: today) }, status: guess.cameTrue)
                }
            } header: {
                Text(NightCopy.string("night.guesses.recent"))
            } footer: {
                SettingsFooter(NightCopy.string("night.guesses.footer"))
            }
        }
    }

    private func guessRow(_ guess: Guess, detail: String?, status: Bool??) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            if let status {
                let (symbol, tone) = Self.check(status)
                Image(systemName: symbol)
                    .foregroundStyle(tone)
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(guess.what)
                    .font(.hub.rowTitle)
                let details = [detail, status.map(Self.word)].compactMap(\.self)
                if !details.isEmpty {
                    Text(details.joined(separator: " · "))
                        .font(.hub.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .combine)
    }

    private static func check(_ cameTrue: Bool?) -> (String, Color) {
        switch cameTrue {
        case true?: ("checkmark.circle.fill", .hub.statusOk)
        case false?: ("xmark.circle", .secondary)
        case nil: ("clock", .secondary)
        }
    }

    private static func word(_ cameTrue: Bool?) -> String {
        switch cameTrue {
        case true?: NightCopy.string("night.guesses.came_true")
        case false?: NightCopy.string("night.guesses.missed")
        case nil: NightCopy.string("night.guesses.unchecked")
        }
    }

    // MARK: Editing

    @ViewBuilder
    private func editor(_ target: Editing) -> some View {
        switch target {
        case .waiting(let item):
            NightLineEditor(
                title: NightCopy.string("night.line.reword"), text: edits[item.id] ?? item.text,
                footer: NightCopy.string("night.line.editor.footer")
            ) { text in
                // Kept on the device until "Adopter": the hub checks the line then.
                if text == item.text { edits[item.id] = nil } else { edits[item.id] = text }
                return nil
            }
        case .adopted(let item):
            NightLineEditor(
                title: NightCopy.string("night.line.reword"), text: item.text, footer: NightCopy.string("night.line.editor.footer")
            ) { text in
                await write(Routes.Portrait.rewordLine(item.id, text: text), inline: true)
            }
        case .fact(let fact):
            NightLineEditor(
                title: NightCopy.string("night.line.reword"), text: fact.text, footer: NightCopy.string("night.fact.editor.footer")
            ) { text in
                await write(Routes.Portrait.rewordFact(fact.id, text: text), inline: true)
            }
        }
    }

    private func isPresent<T>(_ binding: Binding<T?>) -> Binding<Bool> {
        Binding { binding.wrappedValue != nil } set: { if !$0 { binding.wrappedValue = nil } }
    }

    // MARK: Hub

    private var client: any HubClientProtocol { model.repository.client }

    private func load() async {
        do throws(APIError) {
            let fresh = try await client.send(Routes.Portrait.page())
            if fresh.portrait?.waiting?.rev != page?.portrait?.waiting?.rev {
                dropped = []
                edits = [:]
            }
            page = fresh
            error = nil
        } catch {
            self.error = error
        }
        loaded = true
    }

    private func adopt(_ waiting: WaitingPortrait) async {
        let adoption = PortraitAdoption(rev: waiting.rev, drop: dropped.sorted(), edits: edits)
        if await write(Routes.Portrait.adopt(adoption)) == nil {
            dropped = []
            edits = [:]
        }
    }

    /// Sends a write, shows the page it answers. `inline`: the failure goes back to the editor
    /// that sent it rather than above the form.
    @discardableResult
    private func write(_ endpoint: Endpoint<PortraitPage>, inline: Bool = false) async -> String? {
        busy = true
        defer { busy = false }
        do throws(APIError) {
            let answer = try await client.send(endpoint)
            withAnimation { page = answer }
            notice = nil
            return nil
        } catch {
            let text: String
            switch error {
            case .notFound:
                text = NightCopy.string("night.error.gone")
                await load()
            case .changedElsewhere:
                text = NightCopy.string("night.error.changed")
                await load()
            default:
                text = NightCopy.message(error, off: off) ?? ErrorCopy.message(for: error.settingsErrorCase())
            }
            if !inline { withAnimation { notice = text } }
            return text
        }
    }
}

#Preview {
    NavigationStack { SettingsRootView(route: .portrait) }
        .previewEnvironment()
}
