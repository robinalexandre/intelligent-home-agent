import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Envoi des mails (`mail_send`): the assistant sends an email only on the user's tap on that
/// exact email, from a mailbox whose switch is on. Each mailbox's switch (off by default, and
/// impossible where the hub knows no way to send, with its reason), the limits every send keeps,
/// and the sends of the last days. Names, addresses and subjects are the user's: plain text only.
struct MailSendSettings: View {
    @Environment(AppModel.self) private var model
    @State private var accounts: MailSendAccounts?
    @State private var activity: MailSendActivity?
    @State private var loaded = false
    @State private var error: APIError?
    @State private var working: Set<String> = []

    var body: some View {
        Form {
            Section {
                SettingsNotice(symbol: "hand.tap.fill", tone: .hub.tint, text: SettingsCopy.string("settings.mailsend.intro"))
            }
            if let error {
                Section {
                    AssistantErrorRow(error: error, off: SettingsCopy.string("settings.mailsend.off")) {
                        self.error = nil
                        Task { await load() }
                    }
                }
            }
            if !loaded && error == nil {
                Section { ProgressView().frame(maxWidth: .infinity) }
            }
            if let accounts { accountsSection(accounts) }
            if let activity { activitySection(activity) }
        }
        .settingsForm()
        .navigationTitle(SettingsCopy.string("settings.mailsend.title"))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .task { await load() }
        .refreshable { await load() }
    }

    // MARK: Sections

    private func accountsSection(_ page: MailSendAccounts) -> some View {
        Section {
            if page.accounts.isEmpty {
                Text(SettingsCopy.string("settings.mailsend.accounts.empty"))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
            }
            ForEach(page.accounts) { account in
                MailSendAccountRow(account: account) { on in Task { await setSend(account, on) } }
                    .disabled(!account.canSend || working.contains(account.name))
            }
        } header: {
            Text(SettingsCopy.string("settings.mailsend.accounts"))
        } footer: {
            SettingsFooter(SettingsCopy.string("settings.mailsend.limits \(page.perHour) \(page.undoSeconds)"))
        }
    }

    private func activitySection(_ activity: MailSendActivity) -> some View {
        Section {
            if activity.sends.isEmpty {
                Text(SettingsCopy.string("settings.mailsend.activity.empty"))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
            }
            ForEach(activity.sends) { send in
                MailSendRow(send: send)
            }
        } header: {
            Text(SettingsCopy.string("settings.mailsend.activity \(activity.days)"))
        }
    }

    // MARK: Hub

    private var client: any HubClientProtocol { model.repository.client }

    private func load() async {
        do throws(APIError) {
            accounts = try await client.send(Routes.MailSend.accounts())
            activity = try await client.send(Routes.MailSend.activity())
            error = nil
        } catch {
            self.error = error
        }
        loaded = true
    }

    /// The switch answers at once; a refusal puts it back.
    private func setSend(_ account: MailSendAccount, _ on: Bool) async {
        guard let index = accounts?.accounts.firstIndex(where: { $0.name == account.name }) else { return }
        accounts?.accounts[index].send = on
        working.insert(account.name)
        defer { working.remove(account.name) }
        do throws(APIError) {
            let saved = try await client.send(Routes.MailSend.setSend(account.name, on)).account
            if let index = accounts?.accounts.firstIndex(where: { $0.name == account.name }) { accounts?.accounts[index] = saved }
        } catch {
            if let index = accounts?.accounts.firstIndex(where: { $0.name == account.name }) { accounts?.accounts[index].send = account.send }
            withAnimation { self.error = error }
        }
    }
}

/// A mailbox: its name and address, and its switch; where it cannot send, why, in the hub's words.
private struct MailSendAccountRow: View {
    let account: MailSendAccount
    let toggle: (Bool) -> Void

    var body: some View {
        Toggle(isOn: Binding(get: { account.canSend && account.send }, set: toggle)) {
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(account.name)
                    .font(.hub.rowTitle)
                if !account.address.isEmpty {
                    Text(account.address)
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                }
                if !account.canSend {
                    Text(account.why ?? SettingsCopy.string("settings.mailsend.cannot_send"))
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .tint(Color.hub.tint)
    }
}

/// One send: its subject, who it went to, what became of it and when, and where its copy and its
/// draft are.
private struct MailSendRow: View {
    let send: MailSend

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
            SettingsGlyphColumn {
                Image(systemName: symbol)
                    .foregroundStyle(color)
            }
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(send.subject)
                    .font(.hub.rowTitle)
                    .lineLimit(2)
                if !send.to.isEmpty { recipients(SettingsCopy.string("settings.mailsend.to \(send.to.joined(separator: ", "))")) }
                if !send.cc.isEmpty { recipients(SettingsCopy.string("settings.mailsend.cc \(send.cc.joined(separator: ", "))")) }
                if !send.bcc.isEmpty { recipients(SettingsCopy.string("settings.mailsend.bcc \(send.bcc.joined(separator: ", "))")) }
                Text(line)
                    .font(.footnote)
                    .foregroundStyle(send.status == .failed ? Color.hub.statusAttentionText : .secondary)
                if let error = send.error, !error.isEmpty, send.status == .failed {
                    Text(error)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let copies {
                    Text(copies)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .combine)
    }

    /// Every address, never cut.
    private func recipients(_ text: String) -> some View {
        Text(text)
            .font(.hub.rowContext)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
    }

    /// "Envoyé · iCloud · il y a 2 h · 1 pièce jointe".
    private var line: String {
        var parts = [status]
        if !send.account.isEmpty { parts.append(send.account) }
        if let at = send.at { parts.append(RelativeAge().ago(at, now: HubClock.now)) }
        if !send.attachments.isEmpty { parts.append(SettingsCopy.string("settings.mailsend.attachments \(send.attachments.count)")) }
        return parts.joined(separator: " · ")
    }

    private var copies: String? {
        var parts: [String] = []
        switch send.sentCopy {
        case .saved?: parts.append(SettingsCopy.string("settings.mailsend.copy.saved"))
        case .byProvider?: parts.append(SettingsCopy.string("settings.mailsend.copy.by_provider"))
        case .notSaved?: parts.append(SettingsCopy.string("settings.mailsend.copy.not_saved"))
        case .unknown?, nil: break
        }
        switch send.draft {
        case .inTrash?: parts.append(SettingsCopy.string("settings.mailsend.draft.in_trash"))
        case .kept?: parts.append(SettingsCopy.string("settings.mailsend.draft.kept"))
        case .unknown?, nil: break
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    private var status: String {
        switch send.status {
        case .sent: SettingsCopy.string("settings.mailsend.status.sent")
        case .failed: SettingsCopy.string("settings.mailsend.status.failed")
        case .cancelled: SettingsCopy.string("settings.mailsend.status.cancelled")
        case .held: SettingsCopy.string("settings.mailsend.status.held")
        case .unknown: SettingsCopy.string("settings.mailsend.status.unknown")
        }
    }

    private var symbol: String {
        switch send.status {
        case .sent: "paperplane.fill"
        case .failed: "exclamationmark.circle.fill"
        case .cancelled: "arrow.uturn.backward.circle"
        case .held: "clock"
        case .unknown: "envelope"
        }
    }

    private var color: Color {
        switch send.status {
        case .sent: .hub.statusOk
        case .failed: .hub.statusAttention
        case .held: .hub.statusPending
        case .cancelled, .unknown: .secondary
        }
    }
}

#Preview {
    NavigationStack { SettingsRootView(route: .mailSend) }
        .previewEnvironment()
}
