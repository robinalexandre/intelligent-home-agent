#if os(iOS)
import HubCore
import HubDesign
import SwiftUI

/// Réglages › Santé (iPhone and iPad). Every type is the person's tick: nothing is read from Apple
/// Health before it, and unticking one makes the hub forget what it holds of it. What is read goes
/// to the paired hub only, never to iCloud nor to the publisher of the app.
struct HealthSettings: View {
    @Environment(AppModel.self) private var model
    @State private var offered: [HealthDataType]?
    @State private var confirmsOff = false
    @State private var refused: HealthDataType?

    private var health: HealthSync { model.health }

    var body: some View {
        Form {
            if health.showsIntro {
                Section {
                    Label(HealthCopy.string("health.intro"), systemImage: "heart.text.square.fill")
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                }
            }
            Section {
                Button {
                    Task {
                        let now = await health.allowAll(offered ?? HealthDataType.allCases)
                        if !now { refused = .steps }
                    }
                } label: {
                    Label(HealthCopy.string("health.allow_all"), systemImage: "checkmark.circle.fill")
                }
                .disabled(health.isWorking)
            } footer: {
                SettingsFooter(HealthCopy.string("health.allow_all.footer"))
            }
            Section {
                ForEach(offered ?? HealthDataType.allCases) { type in
                    Toggle(isOn: binding(type)) {
                        Label(HealthCopy.name(type), systemImage: HealthCopy.symbol(type))
                    }
                    .disabled(health.isWorking)
                }
            } header: {
                Text(HealthCopy.string("health.types.header"))
            } footer: {
                SettingsFooter(HealthCopy.string("health.types.footer"))
            }

            if !health.enabled.isEmpty {
                Section {
                    LabeledContent {
                        Text(lastUpload).foregroundStyle(.secondary)
                    } label: {
                        Label(HealthCopy.string("health.sync.last"), systemImage: "arrow.up.circle")
                    }
                    Button {
                        Task { await health.sendNow() }
                    } label: {
                        Label(
                            health.isWorking ? HealthCopy.string("health.sync.working") : HealthCopy.string("health.sync.now"),
                            systemImage: "arrow.triangle.2.circlepath")
                    }
                    .disabled(health.isWorking)
                } footer: {
                    SettingsFooter(HealthCopy.string("health.sync.footer"))
                }

                Section {
                    Button(role: .destructive) {
                        confirmsOff = true
                    } label: {
                        Label(HealthCopy.string("health.off.all"), systemImage: "trash")
                    }
                } footer: {
                    SettingsFooter(HealthCopy.string("health.off.footer"))
                }
            }
        }
        .task { offered = await health.offered() ?? HealthDataType.allCases }
        .onDisappear { health.showsIntro = false }
        .confirmationDialog(HealthCopy.string("health.off.confirm.title"), isPresented: $confirmsOff, titleVisibility: .visible) {
            Button(HealthCopy.string("health.off.confirm.action"), role: .destructive) {
                Task { await health.turnOffAll() }
            }
        } message: {
            Text(HealthCopy.string("health.off.confirm.message"))
        }
        .alert(HealthCopy.string("health.refused.title"), isPresented: Binding(get: { refused != nil }, set: { if !$0 { refused = nil } })) {
        } message: {
            Text(HealthCopy.string("health.refused.message"))
        }
    }

    private func binding(_ type: HealthDataType) -> Binding<Bool> {
        Binding(
            get: { health.isOn(type) },
            set: { on in
                Task {
                    let now = await health.set(type, on: on)
                    if on && !now { refused = type }
                }
            })
    }

    private var lastUpload: String {
        guard let date = health.lastUpload else { return HealthCopy.string("health.sync.never") }
        return date.formatted(.relative(presentation: .named).locale(.hub))
    }
}

#Preview {
    NavigationStack { SettingsRootView(route: .section(.health)) }
        .previewEnvironment()
}
#endif
