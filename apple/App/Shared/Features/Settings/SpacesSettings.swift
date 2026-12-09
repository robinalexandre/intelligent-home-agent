import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Espaces: the space the app opens on, the reminder groups that count as Pro (a server
/// setting shared by every device), and the Focus filter.
struct SpacesSettings: View {
    @Environment(SettingsStore.self) private var settings
    @Environment(AppLock.self) private var lock
    @Environment(\.openURL) private var openURL
    @State private var newGroup = ""
    @State private var saveError: APIError?
    @FocusState private var addingGroup: Bool

    var body: some View {
        Form {
            Section {
                Picker(SettingsCopy.string("settings.spaces.launch"), selection: settings.device(\.launchScope)) {
                    ForEach(DeviceSettings.LaunchScope.allCases, id: \.self) { value in
                        Text(SettingsCopy.launchScope(value)).tag(value)
                    }
                }
                .settingsChoiceStyle()
            } header: {
                SettingsMacHidden(SettingsCopy.string("settings.spaces.launch"))
            } footer: {
                SettingsFooter(SettingsCopy.string("settings.spaces.launch.footer"))
            }

            Section {
                SettingsLoadState(state: settings.state, rows: 2) { Task { await settings.refresh() } }
                if let groups = settings.state.value?.proGroups {
                    if groups.isEmpty {
                        Text(SettingsCopy.string("settings.spaces.groups.empty"))
                            .font(.hub.rowContext)
                            .foregroundStyle(.secondary)
                    }
                    ForEach(groups, id: \.self) { group in
                        groupRow(group, in: groups)
                    }
                    .onDelete { offsets in
                        var copy = groups
                        copy.remove(atOffsets: offsets)
                        save(copy)
                    }
                    addRow(groups)
                }
                if let saveError {
                    SettingsErrorRow(error: saveError) { self.saveError = nil }
                }
            } header: {
                Text(SettingsCopy.string("settings.spaces.groups"))
            } footer: {
                SettingsFooter(SettingsCopy.string("settings.spaces.groups.footer"))
            }

            ConfidentialSettings()

            Section {
                Button {
                    if let url = SettingsLinks.focus { openURL(url) }
                } label: {
                    HStack(spacing: Spacing.m) {
                        SettingsIcon(symbol: "moon.fill", color: .hub.tint)
                        Text(SettingsCopy.string("settings.spaces.focus.open"))
                            .foregroundStyle(.primary)
                        Spacer(minLength: Spacing.s)
                        Image(systemName: "arrow.up.forward")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(.tertiary)
                            .accessibilityHidden(true)
                    }
                    .contentShape(.rect)
                }
                #if os(macOS)
                .buttonStyle(.plain)
                #endif
            } header: {
                Text(SettingsCopy.string("settings.spaces.focus"))
            } footer: {
                SettingsFooter(SettingsCopy.string("settings.spaces.focus.footer"))
            }
        }
        .task { await settings.refresh() }
    }

    private func groupRow(_ group: String, in groups: [String]) -> some View {
        HStack(spacing: Spacing.m) {
            SpaceMarker(.pro)
            Text(group)
                .font(.hub.rowTitle)
            Spacer(minLength: Spacing.s)
            #if os(macOS)
            Button(CommonCopy.delete, systemImage: "minus.circle.fill", role: .destructive) {
                save(groups.filter { $0 != group })
            }
            .labelStyle(.iconOnly)
            .buttonStyle(.borderless)
            .foregroundStyle(.secondary)
            #endif
        }
        .accessibilityElement(children: .combine)
        .accessibilityAction(named: CommonCopy.delete) { save(groups.filter { $0 != group }) }
        .contextMenu {
            Button(CommonCopy.delete, systemImage: "trash", role: .destructive) {
                save(groups.filter { $0 != group })
            }
        }
    }

    private func addRow(_ groups: [String]) -> some View {
        HStack(spacing: Spacing.m) {
            Image(systemName: "plus.circle.fill")
                .foregroundStyle(Color.hub.statusOk)
                .accessibilityHidden(true)
            TextField(SettingsCopy.string("settings.spaces.groups.add"), text: $newGroup)
                .focused($addingGroup)
                .autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
                .submitLabel(.done)
                .onSubmit { add(to: groups) }
            if !newGroup.trimmingCharacters(in: .whitespaces).isEmpty {
                Button(SettingsCopy.string("settings.spaces.groups.add.button")) { add(to: groups) }
                    .buttonStyle(.borderless)
                    .font(.hub.rowContext.weight(.semibold))
            }
        }
    }

    private func add(to groups: [String]) {
        let name = newGroup
        newGroup = ""
        guard !name.trimmingCharacters(in: .whitespaces).isEmpty else { return }
        save(groups + [name])
    }

    /// A group decides what the Pro lock hides: changing them asks for the owner while locked.
    private func save(_ groups: [String]) {
        saveError = nil
        Task {
            guard await lock.unlock() else { return }
            do throws(APIError) {
                try await settings.setProGroups(groups)
            } catch {
                withAnimation { saveError = error }
            }
        }
    }
}

enum SettingsLinks {
    /// The Focus settings: the system's own pane on Mac; on iPhone, Lineup's page in Réglages,
    /// one step from Concentration (iOS has no public link to it).
    static var focus: URL? {
        #if os(macOS)
        URL(string: "x-apple.systempreferences:com.apple.Focus-Settings.extension")
        #else
        URL(string: UIApplication.openSettingsURLString)
        #endif
    }

    /// The app's notification settings in the system.
    static var notifications: URL? {
        #if os(macOS)
        URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension")
        #else
        URL(string: UIApplication.openNotificationSettingsURLString)
        #endif
    }
}

extension View {
    /// A short list of choices: checkmark rows on iPhone, a pop-up menu on Mac.
    func settingsChoiceStyle() -> some View {
        #if os(macOS)
        pickerStyle(.menu)
        #else
        pickerStyle(.inline).labelsHidden()
        #endif
    }
}

#Preview {
    NavigationStack { SettingsRootView(route: .section(.spaces)) }
        .previewEnvironment()
}
