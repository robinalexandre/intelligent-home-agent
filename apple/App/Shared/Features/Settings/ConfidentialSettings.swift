import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Confidential work: the sites, repositories and computers whose items the hub files as Pro
/// (`HUB_PRO_HOSTS`, `HUB_PRO_REPOS`, `HUB_PRO_MACHINES`), edited here and kept by the hub.
/// Shown only when the hub answers the three lists.
struct ConfidentialSettings: View {
    @Environment(SettingsStore.self) private var settings
    @Environment(AppLock.self) private var lock
    @State private var saveError: APIError?

    var body: some View {
        if let current = settings.state.value, current.hasConfidential {
            Section {
                EmptyView()
            } header: {
                Text(SettingsCopy.string("settings.confidential.title"))
            } footer: {
                SettingsFooter(SettingsCopy.string("settings.confidential.intro"))
            }
            list(.hosts, key: "hosts", in: current)
            list(.repos, key: "repos", in: current)
            list(.machines, key: "machines", in: current)
            if let saveError {
                Section { SettingsErrorRow(error: saveError) { self.saveError = nil } }
            }
        }
    }

    private func list(_ list: SettingsStore.ConfidentialList, key: String, in current: HubSettings) -> some View {
        ConfidentialNames(
            title: SettingsCopy.string("settings.confidential.\(key)"),
            help: SettingsCopy.string("settings.confidential.\(key).help"),
            placeholder: SettingsCopy.string("settings.confidential.\(key).placeholder"),
            names: list.names(in: current)
        ) { names in save(list, names) }
    }

    /// What is confidential decides what the Pro lock hides: changing it asks for the owner
    /// while locked.
    private func save(_ list: SettingsStore.ConfidentialList, _ names: [String]) {
        saveError = nil
        Task {
            guard await lock.unlock() else { return }
            do throws(APIError) {
                try await settings.setConfidential(list, names)
            } catch {
                withAnimation { saveError = error }
            }
        }
    }
}

private struct ConfidentialNames: View {
    let title: String
    let help: String
    let placeholder: String
    let names: [String]
    let save: ([String]) -> Void
    @State private var draft = ""

    var body: some View {
        Section {
            if names.isEmpty {
                Text(SettingsCopy.string("settings.confidential.empty"))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
            }
            ForEach(names, id: \.self) { name in
                HStack(spacing: Spacing.m) {
                    SpaceMarker(.pro)
                    Text(name).font(.hub.rowTitle)
                    Spacer(minLength: Spacing.s)
                    #if os(macOS)
                    Button(CommonCopy.delete, systemImage: "minus.circle.fill", role: .destructive) { remove(name) }
                        .labelStyle(.iconOnly)
                        .buttonStyle(.borderless)
                        .foregroundStyle(.secondary)
                    #endif
                }
                .accessibilityElement(children: .combine)
                .accessibilityAction(named: CommonCopy.delete) { remove(name) }
                .contextMenu {
                    Button(CommonCopy.delete, systemImage: "trash", role: .destructive) { remove(name) }
                }
            }
            .onDelete { offsets in
                var copy = names
                copy.remove(atOffsets: offsets)
                save(copy)
            }
            HStack(spacing: Spacing.m) {
                Image(systemName: "plus.circle.fill")
                    .foregroundStyle(Color.hub.statusOk)
                    .accessibilityHidden(true)
                TextField(placeholder, text: $draft)
                    .autocorrectionDisabled()
                    #if os(iOS)
                    .textInputAutocapitalization(.never)
                    #endif
                    .submitLabel(.done)
                    .onSubmit(add)
                if !draft.trimmingCharacters(in: .whitespaces).isEmpty {
                    Button(SettingsCopy.string("settings.spaces.groups.add.button"), action: add)
                        .buttonStyle(.borderless)
                        .font(.hub.rowContext.weight(.semibold))
                }
            }
        } header: {
            Text(title)
        } footer: {
            SettingsFooter(help)
        }
    }

    private func remove(_ name: String) {
        save(names.filter { $0 != name })
    }

    private func add() {
        let name = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        draft = ""
        guard !name.isEmpty, !names.contains(name) else { return }
        save(names + [name])
    }
}
