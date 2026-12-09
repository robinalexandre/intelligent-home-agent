import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Makes a goal, or changes one: what it measures (only what a source can measure now), over
/// which period, and the figure to reach. A body goal (weight, body fat) has no period; a goal's
/// metric never changes. The hub checks every value again and says which one it refuses.
struct GoalFormView: View {
    let goal: Goal?
    let catalog: GoalCatalog
    let saved: () -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    @State private var metric: GoalMetric
    @State private var period: GoalPeriod
    @State private var target: String
    @State private var label: String
    @State private var error: APIError?
    @State private var saving = false
    /// One key per form, kept across a retry so the hub makes the goal once.
    @State private var key = UUID().uuidString.lowercased()

    init(goal: Goal?, catalog: GoalCatalog, saved: @escaping () -> Void) {
        self.goal = goal
        self.catalog = catalog
        self.saved = saved
        _metric = State(initialValue: goal?.metric ?? catalog.offered.first ?? .sessions)
        _period = State(initialValue: goal?.period.flatMap { $0 == .unknown ? nil : $0 } ?? .week)
        _target = State(initialValue: goal.map { ActivityCopy.number($0.target) } ?? "")
        _label = State(initialValue: goal?.label ?? "")
    }

    var body: some View {
        Form {
            if let error {
                Section { SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusPending, text: message(error)) }
            }
            Section {
                if goal == nil {
                    Picker(ActivityCopy.string("activity.form.metric"), selection: $metric) {
                        ForEach(catalog.offered, id: \.self) { Text(ActivityCopy.metric($0)).tag($0) }
                    }
                } else {
                    LabeledContent(ActivityCopy.string("activity.form.metric")) { Text(ActivityCopy.metric(metric)) }
                }
                if !metric.isBody {
                    Picker(ActivityCopy.string("activity.form.period"), selection: $period) {
                        ForEach(catalog.periods.filter { $0 != .unknown }, id: \.self) {
                            Text(ActivityCopy.period($0) ?? "").tag($0)
                        }
                    }
                }
                LabeledContent(ActivityCopy.string("activity.form.target")) {
                    TextField(ActivityCopy.string("activity.form.target.placeholder"), text: $target)
                        .multilineTextAlignment(.trailing)
                        #if os(iOS)
                        .keyboardType(.decimalPad)
                        #endif
                }
                TextField(ActivityCopy.string("activity.form.label"), text: $label)
            } footer: {
                SettingsFooter(ActivityCopy.string(metric.isBody ? "activity.form.footer.body" : "activity.form.footer"))
            }
        }
        .settingsForm()
        .navigationTitle(ActivityCopy.string(goal == nil ? "activity.form.title.new" : "activity.form.title.edit"))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button(CommonCopy.cancel) { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button(CommonCopy.save) { Task { await save() } }
                    .disabled(saving || Self.parse(target) == nil)
            }
        }
    }

    private var input: GoalInput {
        GoalInput(
            metric: goal == nil ? metric : nil, period: metric.isBody ? nil : period, target: Self.parse(target),
            label: label.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    private func save() async {
        saving = true
        defer { saving = false }
        do throws(APIError) {
            let client = model.repository.client
            if let goal {
                _ = try await client.send(Routes.Goals.update(goal.id, input))
            } else {
                _ = try await client.send(Routes.Goals.create(input, idempotencyKey: key))
            }
            saved()
            dismiss()
        } catch {
            withAnimation { self.error = error }
        }
    }

    private func message(_ error: APIError) -> String {
        switch error {
        case .invalid(_, let detail): ActivityCopy.string("activity.form.invalid \(detail)")
        default: ErrorCopy.message(for: error.errorCase)
        }
    }

    private static func parse(_ text: String) -> Double? {
        let cleaned = text.replacingOccurrences(of: ",", with: ".").filter { $0.isNumber || $0 == "." }
        guard !cleaned.isEmpty, let value = Double(cleaned), value > 0 else { return nil }
        return value
    }
}
