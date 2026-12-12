import HubAPI
import HubCore
import HubDesign
import Observation
import SwiftUI

/// Projets (docs/hub-api.md §33): long tasks planned in dated steps, and in Perso the goals as
/// measured projects. The assistant drafts the steps, the user validates them here, and each
/// validated step is a reminder. Nothing here books or pays: a step is for the user to do.
struct ProjectsRootView: View {
    let route: ProjectsRoute

    var body: some View {
        switch route {
        case .list(let space): ProjectsListScreen(space: space)
        case .plan(let id, let space): PlanScreen(id: id, space: space)
        }
    }
}

/// A change made on one screen that the other must read again.
@MainActor @Observable
final class ProjectsChanges {
    static let shared = ProjectsChanges()
    private(set) var version = 0

    func changed() { version += 1 }
}

struct ProjectsListScreen: View {
    let space: Space
    @Environment(AppModel.self) private var model
    @State private var page: ProjectsPage?
    @State private var loaded = false
    @State private var error: APIError?
    @State private var creating = false
    private let changes = ProjectsChanges.shared

    var body: some View {
        Form {
            if let error {
                Section {
                    AssistantErrorRow(error: error, off: ProjectsCopy.string("projects.off")) {
                        self.error = nil
                        Task { await load() }
                    }
                }
            }
            if !loaded && error == nil {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
            if let page {
                let plans = page.plans(in: space)
                let goals = space == .perso ? page.goals : []
                if plans.isEmpty && goals.isEmpty {
                    Section {
                        VStack(alignment: .leading, spacing: Spacing.xs) {
                            Text(ProjectsCopy.string("projects.empty.title")).font(.hub.rowTitle.weight(.semibold))
                            Text(ProjectsCopy.string("projects.empty.text"))
                                .font(.hub.rowContext)
                                .foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .padding(.vertical, Spacing.xxs)
                        Button(ProjectsCopy.string("projects.new"), systemImage: "plus") { creating = true }
                    }
                }
                if !plans.isEmpty {
                    Section(ProjectsCopy.string("projects.section.plans")) {
                        ForEach(plans) { plan in
                            PaneLink(value: Route.projects(.plan(id: plan.id, space: space))) { PlanRow(plan: plan) }
                        }
                    }
                }
                if !goals.isEmpty {
                    Section {
                        ForEach(goals) { goal in
                            Button { model.router.open(.activity) } label: { MeasuredRow(goal: goal) }
                                .buttonStyle(.plain)
                        }
                    } header: {
                        Text(ProjectsCopy.string("projects.section.goals"))
                    } footer: {
                        SettingsFooter(ProjectsCopy.string("projects.goals.footer"))
                    }
                }
            }
        }
        .settingsForm()
        .navigationTitle(space == .pro ? Place.proProjects.title : Place.persoProjects.title)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.automatic)
        #endif
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button(ProjectsCopy.string("projects.new"), systemImage: "plus") { creating = true }
                    .disabled(page == nil)
            }
        }
        .task(id: changes.version) { await load() }
        .refreshable { await load() }
        .sheet(isPresented: $creating) {
            NavigationStack {
                NewProjectSheet(space: space) { made in
                    changes.changed()
                    model.router.open(.projects(.plan(id: made.id, space: space)))
                }
            }
        }
    }

    private func load() async {
        do throws(APIError) {
            page = try await model.repository.client.send(Routes.Projects.list())
            error = nil
        } catch {
            self.error = error
        }
        loaded = true
    }
}

private struct PlanRow: View {
    let plan: ProjectPlan

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xxs) {
            Text(plan.title).font(.hub.rowTitle).lineLimit(2)
            Text(ProjectsCopy.counts(plan.progress))
                .font(.hub.rowContext)
                .foregroundStyle(.secondary)
                .lineLimit(2)
            if let next = plan.progress.next {
                Text(ProjectsCopy.string("projects.next \(ProjectsCopy.day(next))")).font(.footnote)
            }
        }
        .padding(.vertical, Spacing.xxs)
        .accessibilityElement(children: .combine)
    }
}

/// A goal shown as a measured project: the ring and where it stands, as in Activity.
private struct MeasuredRow: View {
    let goal: Goal

    var body: some View {
        HStack(spacing: Spacing.m) {
            GoalRing(goal: goal)
                .frame(width: 44, height: 44)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(ActivityCopy.title(goal)).font(.hub.rowTitle).lineLimit(2)
                Text(ActivityCopy.standing(goal)).font(.hub.rowContext).foregroundStyle(.secondary).lineLimit(2)
                Text(ActivityCopy.status(goal.status))
                    .font(.footnote.weight(.medium))
                    .foregroundStyle(GoalRing.textTone(goal.status))
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, Spacing.xxs)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }
}

// MARK: One plan

struct PlanScreen: View {
    let id: String
    let space: Space
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var plan: ProjectPlan?
    @State private var remindersAvailable = true
    @State private var loaded = false
    @State private var error: APIError?
    @State private var busy = false
    @State private var adding = false
    @State private var confirmingDelete = false
    /// The drafts taken out of the validation: every draft is in unless unticked.
    @State private var unticked: Set<String> = []
    /// A step changed since the user saw it: nothing was made, and the plan is read again.
    @State private var changedSinceShown = false
    /// One key per validation, kept across a retry so the reminders are made once.
    @State private var validation = UUID().uuidString.lowercased()
    private let changes = ProjectsChanges.shared

    var body: some View {
        Form {
            if let error {
                Section {
                    AssistantErrorRow(error: error, off: ProjectsCopy.string("projects.off")) {
                        self.error = nil
                        Task { await load() }
                    }
                }
            }
            if !loaded && error == nil {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
            if changedSinceShown {
                Section {
                    SettingsNotice(
                        symbol: "exclamationmark.circle.fill", tone: .hub.statusPending,
                        text: ProjectsCopy.string("projects.validate.changed"))
                }
            }
            if let plan {
                if !plan.notes.isEmpty {
                    Section(ProjectsCopy.string("projects.plan.notes")) { Text(plan.notes) }
                }
                Section {
                    if plan.steps.isEmpty {
                        Text(ProjectsCopy.string("projects.plan.no_steps")).foregroundStyle(.secondary)
                    }
                    ForEach(plan.steps) { step in
                        PlanStepRow(
                            step: step, busy: busy, picked: !unticked.contains(step.id),
                            pick: { on in
                                if on { unticked.remove(step.id) } else { unticked.insert(step.id) }
                            }
                        ) { done in Task { await finish(step, done: done) } }
                            .swipeActions {
                                if step.state == .draft {
                                    Button(CommonCopy.delete, systemImage: "trash", role: .destructive) { Task { await remove(step) } }
                                }
                            }
                    }
                    Button(ProjectsCopy.string("projects.step.add"), systemImage: "plus") { adding = true }
                } header: {
                    Text(ProjectsCopy.string("projects.plan.steps"))
                }
                if !plan.drafts.isEmpty {
                    Section {
                        Button(ProjectsCopy.string("projects.validate.count \(picked(plan).count)"), systemImage: "bell.badge") {
                            Task { await validate() }
                        }
                        .disabled(busy || !remindersAvailable || picked(plan).isEmpty)
                    } footer: {
                        SettingsFooter(ProjectsCopy.string(remindersAvailable ? "projects.validate.footer" : "projects.validate.no_reminders"))
                    }
                }
            }
        }
        .settingsForm()
        .navigationTitle(plan?.title ?? "")
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button(CommonCopy.delete, systemImage: "trash", role: .destructive) { confirmingDelete = true }
                    .disabled(plan == nil)
            }
        }
        .task(id: changes.version) { await load() }
        .refreshable { await load() }
        .sheet(isPresented: $adding) {
            NavigationStack {
                NewStepSheet { step in await add(step) }
            }
        }
        .confirmationDialog(
            ProjectsCopy.string("projects.delete.title"), isPresented: $confirmingDelete, titleVisibility: .visible
        ) {
            Button(CommonCopy.delete, role: .destructive) { Task { await delete() } }
        }
    }

    private func load() async {
        do throws(APIError) {
            let page = try await model.repository.client.send(Routes.Projects.list())
            plan = page.plans.first { $0.id == id }
            remindersAvailable = page.remindersAvailable
            error = plan == nil ? .notFound : nil
        } catch {
            self.error = error
        }
        loaded = true
    }

    private func run(_ work: () async throws(APIError) -> ProjectPlan) async {
        busy = true
        defer { busy = false }
        do throws(APIError) {
            plan = try await work()
            error = nil
            changes.changed()
        } catch {
            if case .server(409, "steps_changed", _) = error {
                changedSinceShown = true
                await load()
            } else {
                withAnimation { self.error = error }
            }
        }
    }

    private func picked(_ plan: ProjectPlan) -> [ProjectStep] {
        plan.drafts.filter { !unticked.contains($0.id) }
    }

    /// The go on the steps ticked, with the digests of what this screen displayed.
    private func validate() async {
        guard let shown = plan else { return }
        let input = ValidateInput(validating: picked(shown), of: shown)
        let client = model.repository.client
        let key = validation
        changedSinceShown = false
        await run { () async throws(APIError) -> ProjectPlan in
            try await client.send(Routes.Projects.validate(id, input, idempotencyKey: key)).project
        }
        validation = UUID().uuidString.lowercased()
    }

    private func finish(_ step: ProjectStep, done: Bool) async {
        let client = model.repository.client
        await run { () async throws(APIError) -> ProjectPlan in
            try await client.send(Routes.Projects.finishStep(id, step: step.id, done: done)).project
        }
    }

    private func remove(_ step: ProjectStep) async {
        guard let plan else { return }
        let client = model.repository.client
        let kept = plan.drafts.filter { $0.id != step.id }.map(StepInput.init)
        await run { () async throws(APIError) -> ProjectPlan in
            try await client.send(Routes.Projects.update(id, PlanInput(steps: kept))).project
        }
    }

    private func add(_ step: StepInput) async -> APIError? {
        guard let plan else { return nil }
        let client = model.repository.client
        let drafts = plan.drafts.map(StepInput.init) + [step]
        do throws(APIError) {
            self.plan = try await client.send(Routes.Projects.update(id, PlanInput(steps: drafts))).project
            changes.changed()
            return nil
        } catch {
            return error
        }
    }

    private func delete() async {
        do throws(APIError) {
            _ = try await model.repository.client.send(Routes.Projects.delete(id))
            changes.changed()
            dismiss()
        } catch {
            if case .notFound = error { dismiss() } else { self.error = error }
        }
    }
}

private struct PlanStepRow: View {
    let step: ProjectStep
    let busy: Bool
    let picked: Bool
    let pick: (Bool) -> Void
    let toggle: (Bool) -> Void

    var body: some View {
        HStack(alignment: .top, spacing: Spacing.s) {
            if step.state == .draft {
                Button { pick(!picked) } label: {
                    Image(systemName: picked ? "checkmark.square.fill" : "square")
                        .foregroundStyle(picked ? Color.hub.tint : Color.secondary)
                        .frame(width: Spacing.l)
                }
                .buttonStyle(.plain)
                .disabled(busy)
                .accessibilityLabel(ProjectsCopy.string("projects.step.pick \(step.title)"))
                .accessibilityAddTraits(picked ? .isSelected : [])
            } else {
                Button { toggle(step.state != .done) } label: {
                    Image(systemName: step.state == .done ? "checkmark.circle.fill" : "circle")
                        .foregroundStyle(step.state == .done ? Color.hub.statusOkText : Color.secondary)
                        .frame(width: Spacing.l)
                }
                .buttonStyle(.plain)
                .disabled(busy)
                .accessibilityLabel(ProjectsCopy.string(step.state == .done ? "projects.step.undo" : "projects.step.done"))
            }
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(step.title).font(.hub.rowTitle).lineLimit(3)
                Text("\(ProjectsCopy.day(step)) · \(ProjectsCopy.state(step.state))")
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
                if !step.details.isEmpty {
                    Text(step.details).font(.footnote).fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(.vertical, Spacing.xxs)
    }
}

// MARK: Forms

/// A new plan: a title, notes, the space it is for and its first steps, all drafts.
struct NewProjectSheet: View {
    let space: Space
    let made: (ProjectPlan) -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    @State private var title = ""
    @State private var notes = ""
    @State private var chosen: Space?
    @State private var steps: [DraftStep] = []
    @State private var error: APIError?
    @State private var saving = false
    /// One key per form, kept across a retry so the hub makes the plan once.
    @State private var key = UUID().uuidString.lowercased()

    struct DraftStep: Identifiable {
        let id = UUID()
        var title = ""
        var day = Date()
    }

    init(space: Space, made: @escaping (ProjectPlan) -> Void) {
        self.space = space
        self.made = made
        _chosen = State(initialValue: space)
    }

    var body: some View {
        Form {
            if let error {
                Section { SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusPending, text: message(error)) }
            }
            Section {
                TextField(ProjectsCopy.string("projects.form.name"), text: $title)
                TextField(ProjectsCopy.string("projects.form.notes"), text: $notes, axis: .vertical)
                Picker(ProjectsCopy.string("projects.form.space"), selection: $chosen) {
                    Text(ProjectsCopy.string("projects.form.space.both")).tag(Space?.none)
                    Text(ProjectsCopy.string("projects.form.space.perso")).tag(Space?.some(.perso))
                    Text(ProjectsCopy.string("projects.form.space.pro")).tag(Space?.some(.pro))
                }
            }
            Section {
                ForEach($steps) { $step in
                    VStack(alignment: .leading) {
                        TextField(ProjectsCopy.string("projects.form.step.title"), text: $step.title)
                        DatePicker(ProjectsCopy.string("projects.form.step.day"), selection: $step.day, displayedComponents: .date)
                    }
                }
                .onDelete { steps.remove(atOffsets: $0) }
                Button(ProjectsCopy.string("projects.step.add"), systemImage: "plus") { steps.append(DraftStep()) }
            } header: {
                Text(ProjectsCopy.string("projects.plan.steps"))
            } footer: {
                SettingsFooter(ProjectsCopy.string("projects.form.footer"))
            }
        }
        .settingsForm()
        .navigationTitle(ProjectsCopy.string("projects.form.title.new"))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button(CommonCopy.cancel) { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button(CommonCopy.save) { Task { await save() } }
                    .disabled(saving || title.trimmingCharacters(in: .whitespaces).isEmpty || steps.contains { $0.title.trimmingCharacters(in: .whitespaces).isEmpty })
            }
        }
    }

    private func save() async {
        saving = true
        defer { saving = false }
        let input = PlanInput.new(
            title: title.trimmingCharacters(in: .whitespacesAndNewlines),
            notes: notes.trimmingCharacters(in: .whitespacesAndNewlines), space: chosen,
            steps: steps.map { StepInput(title: $0.title.trimmingCharacters(in: .whitespaces), on: LocalDay($0.day, in: .current).description) })
        do throws(APIError) {
            let plan = try await model.repository.client.send(Routes.Projects.create(input, idempotencyKey: key)).project
            made(plan)
            dismiss()
        } catch {
            withAnimation { self.error = error }
        }
    }

    private func message(_ error: APIError) -> String {
        switch error {
        case .invalid(_, let detail): ProjectsCopy.string("projects.form.invalid \(detail)")
        default: ErrorCopy.message(for: error.errorCase)
        }
    }
}

/// One more draft step on a plan.
struct NewStepSheet: View {
    let add: (StepInput) async -> APIError?
    @Environment(\.dismiss) private var dismiss
    @State private var title = ""
    @State private var day = Date()
    @State private var error: APIError?
    @State private var saving = false

    var body: some View {
        Form {
            if let error {
                Section {
                    SettingsNotice(
                        symbol: "exclamationmark.circle.fill", tone: .hub.statusPending,
                        text: { if case .invalid(_, let detail) = error { ProjectsCopy.string("projects.form.invalid \(detail)") } else { ErrorCopy.message(for: error.errorCase) } }())
                }
            }
            Section {
                TextField(ProjectsCopy.string("projects.form.step.title"), text: $title)
                DatePicker(ProjectsCopy.string("projects.form.step.day"), selection: $day, displayedComponents: .date)
            }
        }
        .settingsForm()
        .navigationTitle(ProjectsCopy.string("projects.step.add"))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button(CommonCopy.cancel) { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button(CommonCopy.save) { Task { await save() } }
                    .disabled(saving || title.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
    }

    private func save() async {
        saving = true
        defer { saving = false }
        let step = StepInput(title: title.trimmingCharacters(in: .whitespaces), on: LocalDay(day, in: .current).description)
        if let failed = await add(step) {
            withAnimation { error = failed }
        } else {
            dismiss()
        }
    }
}
