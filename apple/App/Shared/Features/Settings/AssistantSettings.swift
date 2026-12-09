import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// The assistant: what she knows of the user and does by herself, each on its own screen.
/// Portrait (what she learned), Rêves (her nights), Relances (the emails she follows up),
/// Sentinelle (the home's rules and the devices on the Wi-Fi) and Autorisations (the writes she
/// makes without asking). Above them, the main chats she writes in by herself.
struct AssistantSettings: View {
    @Environment(HubCapabilities.self) private var capabilities
    @Environment(AppModel.self) private var model
    @State private var mainChannels: MainChannels?

    var body: some View {
        Form {
            MainChannelsSection(state: $mainChannels)
            ForEach(AssistantScreen.offered(by: capabilities), id: \.self) { screen in
                Section {
                    NavigationLink(value: screen.route) { screen.label }
                } footer: {
                    SettingsFooter(screen.footer(capabilities.assistantName))
                }
            }
        }
        .task { mainChannels = await MainChannelsSection.load(model: model) }
        .refreshable { mainChannels = await MainChannelsSection.load(model: model) }
    }
}

/// The assistant's tab (iPhone) and sidebar item (Mac): the same three screens as Réglages › Assistant,
/// one tap from anywhere. Each opens in the detail pane beside the list when there is room.
struct AssistantHome: View {
    @Environment(HubCapabilities.self) private var capabilities

    var body: some View {
        Form {
            ForEach(AssistantScreen.offered(by: capabilities), id: \.self) { screen in
                Section {
                    PaneLink(value: Route.settings(screen.route)) { screen.label }
                } footer: {
                    SettingsFooter(screen.footer(capabilities.assistantName))
                }
            }
        }
        .settingsForm()
        .navigationTitle(Place.assistant.title)
    }
}

/// One of the assistant's screens, as Réglages › Assistant and the assistant's tab list it.
enum AssistantScreen: CaseIterable {
    case portrait
    case dreams
    case followUps
    case sentinel
    case approvals
    case mailSend

    var route: SettingsRoute {
        switch self {
        case .portrait: .portrait
        case .dreams: .dreams
        case .followUps: .followUps
        case .sentinel: .sentinel
        case .approvals: .approvals
        case .mailSend: .mailSend
        }
    }

    /// The screens of the features the hub serves (one turned off there is not listed).
    @MainActor static func offered(by capabilities: HubCapabilities) -> [Self] {
        allCases.filter { capabilities.missingFeature(for: .settings($0.route)) == nil }
    }

    var label: some View { Label(title, systemImage: symbol) }

    private var title: String {
        switch self {
        case .portrait: NightCopy.portraitTitle
        case .dreams: NightCopy.dreamsTitle
        case .followUps: SettingsCopy.string("settings.followups.title")
        case .sentinel: SettingsCopy.string("settings.sentinel.title")
        case .approvals: SettingsCopy.string("settings.approvals.title")
        case .mailSend: SettingsCopy.string("settings.mailsend.title")
        }
    }

    var symbol: String {
        switch self {
        case .portrait: "person.crop.circle.badge.checkmark"
        case .dreams: "moon.stars.fill"
        case .followUps: "arrowshape.turn.up.left.fill"
        case .sentinel: "shield.lefthalf.filled"
        case .approvals: "checkmark.seal.fill"
        case .mailSend: "paperplane.fill"
        }
    }

    func footer(_ assistantName: String) -> String {
        switch self {
        case .portrait: NightCopy.string("night.portrait.footer \(AssistantName.that(assistantName))")
        case .dreams: NightCopy.string("night.dreams.footer.list \(assistantName)")
        case .followUps: SettingsCopy.string("settings.assistant.followups.footer")
        case .sentinel: SettingsCopy.string("settings.assistant.sentinel.footer")
        case .approvals: SettingsCopy.string("settings.assistant.approvals.footer")
        case .mailSend: SettingsCopy.string("settings.assistant.mailsend.footer")
        }
    }
}

/// A failure on one of the assistant's screens: the feature off on the hub (`404`, or `503 disabled`),
/// a refusal the hub words itself (`409`, `503 storage`), else the message of DESIGN §10.
struct AssistantErrorRow: View {
    let error: APIError
    let off: String
    let retry: @MainActor () -> Void

    var body: some View {
        if let text = Self.message(error, off: off) {
            SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusPending, text: text)
        } else {
            SettingsErrorRow(error: error, retry: retry)
        }
    }

    static func message(_ error: APIError, off: String) -> String? {
        switch error {
        case .notFound, .disabled: off
        case .server(409, "closed"?, _): SettingsCopy.string("settings.assistant.error.closed")
        case .server(409, "too_many"?, _): SettingsCopy.string("settings.assistant.error.too_many")
        case .server(503, "storage"?, _): SettingsCopy.string("settings.assistant.error.storage")
        case .server(409, "cannot_send"?, _): SettingsCopy.string("settings.mailsend.cannot_send")
        case .invalid: SettingsCopy.string("settings.assistant.error.invalid")
        default: nil
        }
    }
}

extension String {
    /// "classer un mail…" → "Classer un mail…": a sentence of the hub's as a row title.
    var sentenceCased: String { prefix(1).uppercased() + dropFirst() }
}

#Preview {
    NavigationStack { SettingsRootView(route: .section(.assistant)) }
        .previewEnvironment()
}
