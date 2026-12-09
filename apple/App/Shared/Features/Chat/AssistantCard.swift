import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI

/// What the assistant's card says under each of its screens, read from the pages those screens
/// already load (docs/hub-api.md §16 to §22), and whether something there waits for the user.
/// Each page is read only while the hub serves its feature; one that fails leaves its row
/// without a line, never the card.
@MainActor @Observable
final class AssistantCardStore {
    private(set) var portrait: PortraitPage?
    private(set) var dreams: DreamsPage?
    private(set) var followUps: [FollowUp]?
    private(set) var sentinel: SentinelOverview?
    private(set) var devices: [NetworkDevice]?
    private(set) var autonomy: AutonomyOverview?
    private(set) var mailSend: MailSendAccounts?

    @ObservationIgnored private let repository: Repository

    init(repository: Repository) {
        self.repository = repository
    }

    func refresh(offered: [AssistantScreen]) async {
        let client = repository.client
        async let portrait = Self.read(offered.contains(.portrait)) { try await client.send(Routes.Portrait.page()) }
        async let dreams = Self.read(offered.contains(.dreams)) { try await client.send(Routes.Dreams.page(days: 2)) }
        async let followUps = Self.read(offered.contains(.followUps)) { try await client.send(Routes.FollowUps.list()) }
        async let sentinel = Self.read(offered.contains(.sentinel)) { try await client.send(Routes.Sentinel.overview()) }
        async let devices = Self.read(offered.contains(.sentinel)) { try await client.send(Routes.Sentinel.devices()) }
        async let autonomy = Self.read(offered.contains(.approvals)) { try await client.send(Routes.Autonomy.overview()) }
        async let mailSend = Self.read(offered.contains(.mailSend)) { try await client.send(Routes.MailSend.accounts()) }
        self.portrait = await portrait
        self.dreams = await dreams
        self.followUps = await followUps?.followups
        self.sentinel = await sentinel
        self.devices = await devices?.devices
        self.autonomy = await autonomy
        self.mailSend = await mailSend
    }

    /// A page the card reads only while its feature is served; a failure leaves it unread.
    private nonisolated static func read<Page: Sendable>(_ offered: Bool, _ load: @Sendable () async throws -> Page) async -> Page? {
        guard offered else { return nil }
        return try? await load()
    }

    var digest: AssistantDigest {
        AssistantDigest(
            portrait: portrait, dreams: dreams, followUps: followUps, sentinel: sentinel, devices: devices, autonomy: autonomy,
            mailSend: mailSend)
    }
}

/// One row's line on the card: what is there now, and whether it waits for the user.
struct AssistantCardLine: Hashable {
    let text: String
    var waits = false
}

/// The card's lines, from the pages as the hub answered them; `nil` for a page not read.
struct AssistantDigest {
    var portrait: PortraitPage?
    var dreams: DreamsPage?
    var followUps: [FollowUp]?
    var sentinel: SentinelOverview?
    var devices: [NetworkDevice]?
    var autonomy: AutonomyOverview?
    var mailSend: MailSendAccounts?

    func line(_ screen: AssistantScreen) -> AssistantCardLine? {
        switch screen {
        case .portrait: portraitLine
        case .dreams: dreamsLine
        case .followUps: followUpsLine
        case .sentinel: sentinelLine
        case .approvals: approvalsLine
        case .mailSend: mailSendLine
        }
    }

    private var mailSendLine: AssistantCardLine? {
        guard let mailSend else { return nil }
        let names = mailSend.sending.map(\.name)
        guard !names.isEmpty else { return AssistantCardLine(text: ChatCopy.string("chat.assistant.mailsend.off")) }
        return AssistantCardLine(text: ChatCopy.text("chat.assistant.mailsend.on \(names.formatted(.list(type: .and).locale(.hub)))"))
    }

    /// Something on the card waits for the user: a portrait to read, last night's thoughts not
    /// answered yet, a follow-up to decide, a new device on the network.
    var waits: Bool {
        AssistantScreen.allCases.contains { line($0)?.waits == true }
    }

    private var portraitLine: AssistantCardLine? {
        guard let portrait else { return nil }
        if let waiting = portrait.portrait?.waiting {
            return AssistantCardLine(text: ChatCopy.text("chat.assistant.portrait.waiting \(waiting.sections.flatMap(\.items).count)"), waits: true)
        }
        let facts = portrait.memory?.facts.count ?? 0
        return AssistantCardLine(
            text: facts > 0 ? ChatCopy.text("chat.assistant.portrait.facts \(facts)") : ChatCopy.string("chat.assistant.portrait.none"))
    }

    private var dreamsLine: AssistantCardLine? {
        guard let dreams else { return nil }
        guard let night = dreams.lastNight else { return AssistantCardLine(text: ChatCopy.string("chat.assistant.dreams.none")) }
        let open: (NightAnswer?) -> Bool = { $0 == nil || $0 == .unknown }
        let waits =
            (night.hasDream && open(night.answer)) || (night.idea.map { open($0.answer) } ?? false)
            || night.facts.contains { open($0.answer) }
        let text =
            if night.hasDream {
                ChatCopy.string("chat.assistant.dreams.dream")
            } else if night.idea != nil {
                ChatCopy.string("chat.assistant.dreams.idea")
            } else {
                ChatCopy.text("chat.assistant.dreams.facts \(night.facts.count)")
            }
        return AssistantCardLine(text: text, waits: waits)
    }

    private var followUpsLine: AssistantCardLine? {
        guard let followUps else { return nil }
        let asked = followUps.filter { $0.status == .asked }.count
        if asked > 0 { return AssistantCardLine(text: ChatCopy.text("chat.assistant.followups.asked \(asked)"), waits: true) }
        let open = followUps.filter { [.waitingSend, .waitingReply].contains($0.status) }.count
        return AssistantCardLine(
            text: open > 0 ? ChatCopy.text("chat.assistant.followups.open \(open)") : ChatCopy.string("chat.assistant.followups.none"))
    }

    private var sentinelLine: AssistantCardLine? {
        let new = devices?.filter { $0.status == .new }.count ?? 0
        if new > 0 { return AssistantCardLine(text: ChatCopy.text("chat.assistant.sentinel.new \(new)"), waits: true) }
        guard let sentinel else { return nil }
        let on = sentinel.rules.filter { $0.enabled && $0.available }.count
        return AssistantCardLine(
            text: on > 0 ? ChatCopy.text("chat.assistant.sentinel.rules \(on)") : ChatCopy.string("chat.assistant.sentinel.none"))
    }

    private var approvalsLine: AssistantCardLine? {
        guard let autonomy else { return nil }
        guard autonomy.settings.enabled else { return AssistantCardLine(text: ChatCopy.string("chat.assistant.approvals.off")) }
        let grants = autonomy.grants.count
        return AssistantCardLine(
            text: grants > 0 ? ChatCopy.text("chat.assistant.approvals.grants \(grants)") : ChatCopy.string("chat.assistant.approvals.none"))
    }
}

/// The assistant's face: its initial on the app's tint, the sparkles without a name.
struct AssistantAvatar: View {
    let name: String
    var size: CGFloat = 28

    var body: some View {
        Circle()
            .fill(Color.hub.tint.gradient)
            .frame(width: size, height: size)
            .overlay {
                if let initial = name.trimmingCharacters(in: .whitespaces).first {
                    Text(String(initial).uppercased())
                        .font(.system(size: size * 0.45, weight: .semibold, design: .rounded))
                        .foregroundStyle(.white)
                } else {
                    Image(systemName: "sparkles")
                        .font(.system(size: size * 0.45, weight: .semibold))
                        .foregroundStyle(.white)
                }
            }
            .accessibilityHidden(true)
    }
}

/// The chat's title, as a contact's in a messaging app: the assistant's face and name, a dot
/// when something waits, and the card one tap away.
struct AssistantCardTitle: View {
    @Environment(HubCapabilities.self) private var capabilities
    @Environment(AssistantCardStore.self) private var card
    @Environment(Router.self) private var router
    @Environment(\.paneContext) private var pane

    var body: some View {
        let name = capabilities.assistantName
        let waits = card.digest.waits
        Button {
            AssistantCard.open(.settings(.assistantCard), in: pane, router: router)
        } label: {
            HStack(spacing: Spacing.s) {
                AssistantAvatar(name: name, size: 26)
                    .overlay(alignment: .topTrailing) {
                        if waits {
                            Circle()
                                .fill(Color.hub.statusAttention)
                                .frame(width: 9, height: 9)
                                .overlay { Circle().stroke(.background, lineWidth: 1.5) }
                                .offset(x: 2, y: -2)
                        }
                    }
                Text(name)
                    .font(.headline)
                    .foregroundStyle(.primary)
                    .lineLimit(1)
                Image(systemName: "chevron.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.tertiary)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(ChatCopy.text("chat.assistant.card \(AssistantName.of(name))"))
        .accessibilityValue(waits ? ChatCopy.string("chat.assistant.waits") : "")
        .accessibilityIdentifier("AssistantCardTitle")
    }
}

enum AssistantCard {
    /// A screen of the assistant opens one level below where it is asked from, Back leading
    /// there: the tab's own path on iPhone, the detail column on Mac.
    @MainActor static func open(_ route: Route, in pane: PaneContext, router: Router) {
        if pane.opensValues {
            pane.select(route)
        } else {
            router.push(route)
        }
    }
}

/// The assistant's card: its face and name, then its screens, each with what is there now,
/// and how to talk to it with Siri. Each screen opens above the card, Back leading to it.
struct AssistantCardScreen: View {
    @Environment(HubCapabilities.self) private var capabilities
    @Environment(AssistantCardStore.self) private var card
    @Environment(Router.self) private var router
    @Environment(\.paneContext) private var pane
    @State private var showsSiri = false

    var body: some View {
        let name = capabilities.assistantName
        let screens = AssistantScreen.offered(by: capabilities)
        let digest = card.digest
        Form {
            Section {
                VStack(spacing: Spacing.s) {
                    AssistantAvatar(name: name, size: 88)
                    Text(name)
                        .font(.title2.weight(.semibold))
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, Spacing.s)
                .listRowBackground(Color.clear)
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.isHeader)
            }
            if !screens.isEmpty {
                Section {
                    ForEach(screens, id: \.self) { screen in
                        Button {
                            AssistantCard.open(.settings(screen.route), in: pane, router: router)
                        } label: {
                            row(screen.cardTitle, symbol: screen.symbol, line: digest.line(screen))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("AssistantCard.\(screen)")
                    }
                }
            }
            Section {
                Button {
                    showsSiri = true
                } label: {
                    row(ChatCopy.string("chat.assistant.siri"), symbol: "mic.badge.plus", line: nil)
                }
                .buttonStyle(.plain)
            }
        }
        .settingsForm()
        .navigationTitle(ChatCopy.text("chat.assistant.card \(AssistantName.of(name))"))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .task { await card.refresh(offered: screens) }
        .refreshable { await card.refresh(offered: screens) }
        .sheet(isPresented: $showsSiri) { SiriGuideSheet() }
    }

    private func row(_ title: String, symbol: String, line: AssistantCardLine?) -> some View {
        HStack(spacing: Spacing.m) {
            Image(systemName: symbol)
                .foregroundStyle(Color.hub.assistantText)
                .frame(width: 26)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(title)
                    .font(.hub.rowTitle)
                    .foregroundStyle(.primary)
                if let line {
                    Text(line.text)
                        .font(.hub.footnote)
                        .foregroundStyle(line.waits ? Color.hub.statusAttentionText : .secondary)
                }
            }
            Spacer(minLength: Spacing.s)
            if line?.waits == true {
                Circle()
                    .fill(Color.hub.statusAttention)
                    .frame(width: 8, height: 8)
                    .accessibilityHidden(true)
            }
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.tertiary)
                .accessibilityHidden(true)
        }
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
    }
}

extension AssistantScreen {
    /// The row's title on the assistant's card, said of the assistant.
    var cardTitle: String {
        switch self {
        case .portrait: ChatCopy.string("chat.assistant.portrait")
        case .dreams: ChatCopy.string("chat.assistant.dreams")
        case .followUps: ChatCopy.string("chat.assistant.followups")
        case .sentinel: ChatCopy.string("chat.assistant.sentinel")
        case .approvals: ChatCopy.string("chat.assistant.approvals")
        case .mailSend: ChatCopy.string("chat.assistant.mailsend")
        }
    }
}

#Preview {
    NavigationStack { SettingsRootView(route: .assistantCard) }
        .previewEnvironment()
}
