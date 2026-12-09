import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// One account: whether it runs, each service it offers (on, paused, read or write), the
/// calendars shown and where new events go, and Retirer le compte after a confirmation. Every
/// switch answers at once; a refusal of the hub puts it back and says why.
struct AccountDetailView: View {
    let accounts: AccountsModel
    let id: String
    /// Opens scrolled to the calendars (the demo's screenshot of them).
    var showsCalendars = false
    @State private var error: APIError?
    @State private var removing = false
    @Environment(\.dismiss) private var dismiss
    @Environment(AppModel.self) private var model

    var body: some View {
        ScrollViewReader { proxy in
            Form {
                if let account = accounts.account(id) {
                    content(account)
                } else {
                    Section {
                        Text(AccountsCopy.string("accounts.gone"))
                            .foregroundStyle(.secondary)
                    }
                }
            }
            .task {
                guard showsCalendars else { return }
                try? await Task.sleep(for: .milliseconds(300))
                proxy.scrollTo(Self.calendarsAnchor, anchor: .top)
            }
        }
        .settingsForm()
        .navigationTitle(accounts.account(id)?.label ?? AccountsCopy.string("accounts.title"))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .confirmationDialog(
            AccountsCopy.string("accounts.remove.title"), isPresented: $removing, titleVisibility: .visible
        ) {
            Button(AccountsCopy.string("accounts.remove"), role: .destructive) { Task { await remove() } }
            Button(CommonCopy.cancel, role: .cancel) {}
        } message: {
            if let account = accounts.account(id) {
                Text(
                    account.source == .server
                        ? AccountsCopy.string("accounts.remove.message.server \(account.label)")
                        : AccountsCopy.string("accounts.remove.message \(account.label)"))
            }
        }
    }

    @ViewBuilder
    private func content(_ account: Account) -> some View {
        let busy = accounts.working.contains(account.id)
        Section {
            HStack(spacing: Spacing.m) {
                AccountProviderIcon(provider: account.provider, side: 40)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(account.address).font(.hub.rowTitle)
                    Text(accounts.provider(account.provider)?.name ?? account.provider.rawValue)
                        .font(.hub.rowContext)
                        .foregroundStyle(.secondary)
                }
            }
            .accessibilityElement(children: .combine)
            if let error {
                AccountsErrorRow(error: error) { self.error = nil }
            }
            if let status = AccountsCopy.status(account) {
                SettingsNotice(symbol: "exclamationmark.triangle.fill", tone: .hub.statusAttention, text: status)
            }
            Toggle(AccountsCopy.string("accounts.active"), isOn: binding(account, \.paused, invert: true) { AccountChanges(paused: !$0) })
                .tint(Color.hub.tint)
        } footer: {
            SettingsFooter(
                account.source == .server
                    ? AccountsCopy.string("accounts.source.server") : AccountsCopy.string("accounts.active.footer"))
        }

        if let mail = account.services.mail { mailSection(account, mail) }
        if let calendar = account.services.calendar { calendarSections(account, calendar) }
        if let contacts = account.services.contacts { contactsSection(account, contacts) }

        Section {
            Button(AccountsCopy.string("accounts.remove"), role: .destructive) { removing = true }
                .disabled(busy)
        }
    }

    // MARK: Services

    private func mailSection(_ account: Account, _ mail: AccountMail) -> some View {
        Section {
            Toggle(isOn: Binding(get: { mail.on }, set: { on in change(account, mail: AccountMailChange(on: on)) { $0.services.mail?.on = on } })) {
                Label(AccountsCopy.service(.mail), systemImage: "envelope")
            }
            if mail.on {
                Picker(
                    AccountsCopy.string("accounts.access"),
                    selection: Binding(
                        get: { mail.access },
                        set: { access in change(account, mail: AccountMailChange(access: access)) { $0.services.mail?.access = access } })
                ) {
                    Text(AccountsCopy.string("accounts.access.read")).tag(AccountAccess.read)
                    Text(AccountsCopy.string("accounts.mail.write")).tag(AccountAccess.write)
                }
                Toggle(
                    AccountsCopy.string("accounts.mail.realtime"),
                    isOn: Binding(
                        get: { mail.realtime },
                        set: { on in change(account, mail: AccountMailChange(realtime: on)) { $0.services.mail?.realtime = on } }))
                if mail.sendAvailable {
                    Toggle(
                        AccountsCopy.string("accounts.mail.send"),
                        isOn: Binding(
                            get: { mail.send }, set: { on in change(account, mail: AccountMailChange(send: on)) { $0.services.mail?.send = on } }))
                    if let why = mail.sendWhy {
                        Text(why).font(.hub.rowContext).foregroundStyle(.secondary)
                    }
                }
                pauseToggle(mail.paused) { paused in change(account, mail: AccountMailChange(paused: paused)) { $0.services.mail?.paused = paused } }
            }
        } header: {
            Text(AccountsCopy.service(.mail))
        } footer: {
            SettingsFooter(
                mail.access == .write ? AccountsCopy.string("accounts.mail.write.footer") : AccountsCopy.string("accounts.mail.read.footer"))
        }
        .tint(Color.hub.tint)
    }

    @ViewBuilder
    private func calendarSections(_ account: Account, _ calendar: AccountCalendars) -> some View {
        Section {
            Toggle(
                isOn: Binding(
                    get: { calendar.on }, set: { on in change(account, calendar: AccountCalendarChange(on: on)) { $0.services.calendar?.on = on } })
            ) {
                Label(AccountsCopy.service(.calendar), systemImage: "calendar")
            }
            .id(Self.calendarsAnchor)
            if calendar.on {
                Picker(
                    AccountsCopy.string("accounts.access"),
                    selection: Binding(
                        get: { calendar.access },
                        set: { access in
                            change(account, calendar: AccountCalendarChange(access: access)) { $0.services.calendar?.access = access }
                        })
                ) {
                    Text(AccountsCopy.string("accounts.access.read")).tag(AccountAccess.read)
                    Text(AccountsCopy.string("accounts.calendar.write")).tag(AccountAccess.write)
                }
                pauseToggle(calendar.paused) { paused in
                    change(account, calendar: AccountCalendarChange(paused: paused)) { $0.services.calendar?.paused = paused }
                }
                ForEach(calendar.calendars) { item in
                    Toggle(isOn: Binding(get: { item.show }, set: { show in pick(account, AccountCalendarPick(id: item.id, show: show)) })) {
                        CalendarName(calendar: item)
                    }
                }
                Button(AccountsCopy.string("accounts.calendars.refresh"), systemImage: "arrow.clockwise") {
                    Task { await refresh(account) }
                }
                .disabled(accounts.working.contains(account.id))
            }
        } header: {
            Text(AccountsCopy.service(.calendar))
        } footer: {
            if calendar.on { SettingsFooter(AccountsCopy.string("accounts.calendars.footer")) }
        }
        .tint(Color.hub.tint)

        let writable = calendar.calendars.filter(\.canWrite)
        if calendar.on, calendar.access == .write, !writable.isEmpty {
            Section {
                ForEach(writable) { item in
                    Toggle(isOn: Binding(get: { item.write }, set: { write in pick(account, AccountCalendarPick(id: item.id, write: write)) })) {
                        CalendarName(calendar: item)
                    }
                }
                Picker(
                    AccountsCopy.string("accounts.calendars.default"),
                    selection: Binding(
                        get: { writable.first(where: \.isDefault)?.id ?? "" },
                        set: { id in if !id.isEmpty { pick(account, AccountCalendarPick(id: id, isDefault: true)) } })
                ) {
                    if !writable.contains(where: \.isDefault) {
                        Text(AccountsCopy.string("accounts.calendars.default.elsewhere")).tag("")
                    }
                    ForEach(writable) { item in Text(item.name).tag(item.id) }
                }
            } header: {
                Text(AccountsCopy.string("accounts.calendars.new_events"))
            } footer: {
                SettingsFooter(AccountsCopy.string("accounts.calendars.new_events.footer"))
            }
            .tint(Color.hub.tint)
        }
    }

    private func contactsSection(_ account: Account, _ contacts: AccountContacts) -> some View {
        Section {
            Toggle(
                isOn: Binding(
                    get: { contacts.on }, set: { on in change(account, contacts: AccountContactsChange(on: on)) { $0.services.contacts?.on = on } })
            ) {
                Label(AccountsCopy.string("accounts.contacts.birthdays"), systemImage: "gift")
            }
            if contacts.on {
                pauseToggle(contacts.paused) { paused in
                    change(account, contacts: AccountContactsChange(paused: paused)) { $0.services.contacts?.paused = paused }
                }
            }
        } header: {
            Text(AccountsCopy.service(.contacts))
        } footer: {
            SettingsFooter(AccountsCopy.string("accounts.contacts.footer"))
        }
        .tint(Color.hub.tint)
    }

    private static let calendarsAnchor = "calendars"

    private func pauseToggle(_ paused: Bool, set: @escaping (Bool) -> Void) -> some View {
        Toggle(AccountsCopy.string("accounts.service.paused"), isOn: Binding(get: { paused }, set: set))
    }

    // MARK: Changes

    private func binding(_ account: Account, _ path: WritableKeyPath<Account, Bool>, invert: Bool, changes: @escaping (Bool) -> AccountChanges)
        -> Binding<Bool>
    {
        Binding {
            invert ? !account[keyPath: path] : account[keyPath: path]
        } set: { value in
            var local = account
            local[keyPath: path] = invert ? !value : value
            if path == \Account.paused { local.status = local.paused ? .paused : .ok }
            send(account, changes(value), local: local)
        }
    }

    private func change(_ account: Account, mail: AccountMailChange, local edit: (inout Account) -> Void) {
        var local = account
        edit(&local)
        send(account, AccountChanges(services: AccountServiceChanges(mail: mail)), local: local)
    }

    private func change(_ account: Account, calendar: AccountCalendarChange, local edit: (inout Account) -> Void) {
        var local = account
        edit(&local)
        send(account, AccountChanges(services: AccountServiceChanges(calendar: calendar)), local: local)
    }

    private func change(_ account: Account, contacts: AccountContactsChange, local edit: (inout Account) -> Void) {
        var local = account
        edit(&local)
        send(account, AccountChanges(services: AccountServiceChanges(contacts: contacts)), local: local)
    }

    private func pick(_ account: Account, _ pick: AccountCalendarPick) {
        var local = account
        if let index = local.services.calendar?.calendars.firstIndex(where: { $0.id == pick.id }) {
            if let show = pick.show { local.services.calendar?.calendars[index].show = show }
            if let write = pick.write { local.services.calendar?.calendars[index].write = write }
            if pick.isDefault == true {
                for i in local.services.calendar?.calendars.indices ?? 0..<0 { local.services.calendar?.calendars[i].isDefault = i == index }
            }
        }
        send(account, AccountChanges(services: AccountServiceChanges(calendar: AccountCalendarChange(calendars: [pick]))), local: local)
    }

    private func send(_ account: Account, _ changes: AccountChanges, local: Account) {
        Task {
            let refused = await accounts.update(account, changes, showing: local)
            withAnimation { error = refused }
        }
    }

    private func refresh(_ account: Account) async {
        let refused = await accounts.refreshCalendars(account)
        withAnimation { error = refused }
    }

    private func remove() async {
        guard let account = accounts.account(id) else { return }
        if let refused = await accounts.remove(account) {
            withAnimation { error = refused }
            return
        }
        model.toasts.show(
            ToastItem(AccountsCopy.string("accounts.removed \(account.label)"), symbol: "trash", symbolColor: .secondary))
        dismiss()
    }
}

/// A calendar's name after its colour.
struct CalendarName: View {
    let calendar: AccountCalendar

    var body: some View {
        HStack(spacing: Spacing.s) {
            Circle()
                .fill(Color(hex: calendar.color) ?? .gray)
                .frame(width: 10, height: 10)
                .accessibilityHidden(true)
            Text(calendar.name)
        }
    }
}

extension Color {
    /// `#rrggbb`, as a provider colours a calendar.
    init?(hex: String?) {
        guard var text = hex?.trimmingCharacters(in: .whitespaces), text.hasPrefix("#") else { return nil }
        text.removeFirst()
        guard text.count == 6, let value = UInt32(text, radix: 16) else { return nil }
        self.init(
            red: Double((value >> 16) & 0xff) / 255, green: Double((value >> 8) & 0xff) / 255, blue: Double(value & 0xff) / 255)
    }
}
