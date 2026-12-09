import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// "Séances prévues" on the Sport home: the days and times the user plans their sessions. Aujourd'hui
/// offers the next session only around them; with none, it is started from here. Hidden on a server
/// that does not plan sessions.
struct PlannedSessionsSection: View {
    @Environment(GuidesStore.self) private var guides
    @Environment(AppModel.self) private var model
    @Environment(ToastCenter.self) private var toasts
    @State private var adding = false
    @State private var saving = false

    var body: some View {
        if guides.plansSessions, let schedule = guides.schedule {
            Section {
                if schedule.slots.isEmpty {
                    Text(SportCopy.string("sport.home.schedule.empty"))
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier("sport.schedule.empty")
                }
                ForEach(schedule.slots) { slot in
                    SlotRow(slot: slot) { remove(slot, from: schedule.slots) }
                        .swipeActions {
                            Button(SportCopy.string("sport.home.schedule.remove"), role: .destructive) {
                                remove(slot, from: schedule.slots)
                            }
                        }
                }
                if schedule.slots.count < Self.maxSlots {
                    Button {
                        adding = true
                    } label: {
                        Label(SportCopy.string("sport.home.schedule.add"), systemImage: "plus.circle")
                    }
                    .disabled(saving)
                    .accessibilityIdentifier("sport.schedule.add")
                    .sheet(isPresented: $adding) {
                        AddSlotSheet { slot in save(schedule.slots + [slot]) }
                    }
                }
            } header: {
                SportSectionTitle(title: SportCopy.string("sport.home.schedule.title"))
            } footer: {
                Text(SportCopy.string("sport.home.schedule.help"))
            }
        }
    }

    static let maxSlots = 14

    private func remove(_ slot: WorkoutSlot, from slots: [WorkoutSlot]) {
        save(slots.filter { $0 != slot })
    }

    private func save(_ slots: [WorkoutSlot]) {
        saving = true
        Task {
            defer { saving = false }
            do throws(APIError) {
                try await guides.saveSchedule(Array(Set(slots)))
                await model.overview.refresh()
            } catch {
                toasts.show(SportLogActions.failure(error))
            }
        }
    }
}

/// "Mardi · 14:00", the weekday in the app's language.
private struct SlotRow: View {
    let slot: WorkoutSlot
    let remove: () -> Void

    var body: some View {
        HStack(spacing: Spacing.m) {
            SportSymbolTile(symbol: "calendar")
            Text(Self.label(slot))
                .font(.hub.rowTitle)
            Spacer(minLength: Spacing.s)
            #if os(macOS)
            Button(SportCopy.string("sport.home.schedule.remove"), systemImage: "minus.circle", action: remove)
                .labelStyle(.iconOnly)
                .buttonStyle(.borderless)
            #endif
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("sport.schedule.slot.\(slot.id)")
        .accessibilityAction(named: SportCopy.string("sport.home.schedule.remove"), remove)
    }

    static func label(_ slot: WorkoutSlot) -> String {
        "\(weekdayName(slot.weekday)) · \(slot.time)"
    }

    static func weekdayName(_ weekday: Int) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.locale = .hub
        let names = calendar.standaloneWeekdaySymbols
        return names[WorkoutSlot(weekday: weekday, time: LocalTime(hour: 0, minute: 0)).calendarWeekday - 1].capitalized(with: .hub)
    }
}

/// A weekday and a time, then "Ajouter un créneau".
private struct AddSlotSheet: View {
    let add: (WorkoutSlot) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var weekday = WorkoutSlot.weekday(fromCalendar: Calendar.current.component(.weekday, from: HubClock.now))
    @State private var time = Calendar.current.date(bySettingHour: 18, minute: 0, second: 0, of: HubClock.now) ?? HubClock.now

    var body: some View {
        NavigationStack {
            Form {
                Picker(SportCopy.string("sport.home.schedule.day"), selection: $weekday) {
                    ForEach(1...7, id: \.self) { day in
                        Text(SlotRow.weekdayName(day)).tag(day)
                    }
                }
                .accessibilityIdentifier("sport.schedule.day")
                DatePicker(SportCopy.string("sport.home.schedule.time"), selection: $time, displayedComponents: .hourAndMinute)
                    .accessibilityIdentifier("sport.schedule.time")
            }
            .navigationTitle(SportCopy.string("sport.home.schedule.add"))
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(CommonCopy.cancel) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(CommonCopy.save) {
                        let parts = Calendar.current.dateComponents([.hour, .minute], from: time)
                        add(WorkoutSlot(weekday: weekday, time: LocalTime(hour: parts.hour ?? 0, minute: parts.minute ?? 0)))
                        dismiss()
                    }
                    .accessibilityIdentifier("sport.schedule.save")
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 320, minHeight: 200)
        #else
        .presentationDetents([.medium])
        #endif
    }
}
