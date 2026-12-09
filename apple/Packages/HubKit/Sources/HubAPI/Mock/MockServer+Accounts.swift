import Foundation
import HubCore

/// The Accounts screen (§28) as the mock hub plays it: a password `wrong` is refused, a Google
/// code `denied` too, a Microsoft code is typed by the flow's second read, and a calendar's
/// write on a Google account signed in read-only asks for a new sign-in.
extension MockServer {
    func accountsRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        let words: Set<String> = ["accounts", "oauth", "google", "app", "web", "microsoft", "flows", "calendars", "refresh"]
        switch (request.method, Self.shape(parts, words: words)) {
        case ("GET", "accounts"):
            return .json(db.accounts)

        case ("POST", "accounts"):
            let form = try request.decode(PasswordAccountForm.self)
            guard let provider = db.accounts.providers.first(where: { $0.rawID == form.provider }) else {
                throw .invalid(field: "provider", detail: "No such provider.")
            }
            guard provider.takesPassword else {
                throw .server(status: 409, code: "not_available", detail: "\(provider.name) signs in on its own page here.")
            }
            let address = form.address.trimmingCharacters(in: .whitespaces)
            guard address.contains("@") || form.username?.isEmpty == false else {
                throw .invalid(field: "address", detail: "address is required.")
            }
            guard !form.password.isEmpty else { throw .invalid(field: "password", detail: "password is required.") }
            if form.password == "wrong" {
                throw .server(status: 422, code: "sign_in_failed", detail: "The server refused the login.")
            }
            if db.accounts.accounts.contains(where: {
                $0.provider.rawValue == form.provider && $0.auth == .password && $0.address.caseInsensitiveCompare(address) == .orderedSame
            }) {
                throw .server(status: 409, code: "exists", detail: "This account is already listed.")
            }
            let offered = provider.servicesWithPassword
            // The hub sends mail when its mailboxes say so (the fixtures').
            let canSend = db.accounts.accounts.contains { $0.services.mail?.sendAvailable == true }
            let account = Account(
                id: "acc_\(db.nextHex(8))", provider: provider.id, label: form.label?.nonEmpty ?? provider.name,
                address: address, auth: .password, source: .app, status: .ok, addedAt: db.clock.now,
                services: Self.services(offered: offered, choices: form.services, calendars: Self.demoCalendars(for: provider.id), canSend: canSend))
            db.accounts.accounts.append(account)
            return .json(AccountResponse(account: account), status: 201)

        case ("POST", "accounts/oauth/google/app"):
            let signIn = try request.decode(GoogleAppSignIn.self)
            guard let google = db.accounts.providers.first(where: { $0.id == .google }), google.signsInWithGoogle else {
                throw .server(status: 409, code: "not_available", detail: "Google sign-in is not set up on this hub.")
            }
            if signIn.services.mail?.on == true, !google.servicesWithSignIn.contains(.mail) {
                throw .server(status: 409, code: "not_available", detail: "Mail from this provider takes an app password here.")
            }
            guard signIn.code != "denied", !signIn.codeVerifier.isEmpty else {
                throw .server(status: 422, code: "sign_in_failed", detail: "Google refused the code.")
            }
            let account = Account(
                id: "acc_\(db.nextHex(8))", provider: .google, label: "Google", address: "sam.demo@gmail.example.com",
                auth: .oauth, source: .app, status: .ok, addedAt: db.clock.now,
                services: Self.services(offered: google.servicesWithSignIn, choices: signIn.services, calendars: Self.demoCalendars(for: .google)))
            db.accounts.accounts.append(account)
            return .json(AccountResponse(account: account), status: 201)

        case ("POST", "accounts/oauth/google/web"), ("POST", "accounts/oauth/microsoft"):
            let start = try request.decode(SignInFlowStart.self)
            let microsoft = parts.last == "microsoft"
            let id = "f_\(db.nextHex(12))"
            let flow = SignInFlow(
                id: id, provider: microsoft ? .microsoft : .google, status: .waiting,
                expiresAt: db.clock.now.addingTimeInterval(microsoft ? 15 * 60 : 10 * 60),
                authorizeURL: microsoft ? nil : URL(string: "https://accounts.google.com/o/oauth2/v2/auth?state=\(id)"),
                userCode: microsoft ? "B7KQ-9XWM" : nil,
                verificationURI: microsoft ? URL(string: "https://microsoft.com/devicelogin") : nil, interval: 5)
            db.accountFlows[id] = (flow, start.services, 0)
            return .json(SignInFlowResponse(flow: flow), status: 201)

        case ("GET", "accounts/flows/*"):
            guard var entry = db.accountFlows[parts[2]] else { throw .notFound }
            entry.reads += 1
            if entry.flow.status == .waiting, entry.reads >= 2 {
                let provider = db.accounts.providers.first { $0.id == entry.flow.provider }
                let account = Account(
                    id: "acc_\(db.nextHex(8))", provider: entry.flow.provider, label: provider?.name ?? "Microsoft",
                    address: "sam.lee@outlook.example.com", auth: .oauth, source: .app, status: .ok, addedAt: db.clock.now,
                    services: Self.services(
                        offered: provider?.servicesWithSignIn ?? [.mail, .calendar], choices: entry.choices,
                        calendars: Self.demoCalendars(for: entry.flow.provider)))
                db.accounts.accounts.append(account)
                entry.flow.status = .done
                entry.flow.account = account
            }
            db.accountFlows[parts[2]] = entry
            return .json(SignInFlowResponse(flow: entry.flow))

        case ("DELETE", "accounts/flows/*"):
            db.accountFlows[parts[2]] = nil
            return .noContent

        case ("PATCH", "accounts/*"):
            guard let index = db.accounts.accounts.firstIndex(where: { $0.id == parts[1] }) else { throw .notFound }
            let changes = try request.decode(AccountChanges.self)
            var account = db.accounts.accounts[index]
            try apply(changes, to: &account)
            db.accounts.accounts[index] = account
            if changes.services?.calendar?.calendars?.contains(where: { $0.isDefault == true }) == true {
                // One default among every account's calendars.
                for other in db.accounts.accounts.indices where other != index {
                    for c in db.accounts.accounts[other].services.calendar?.calendars.indices ?? 0..<0 {
                        db.accounts.accounts[other].services.calendar?.calendars[c].isDefault = false
                    }
                }
            }
            return .json(AccountResponse(account: account))

        case ("POST", "accounts/*/calendars/refresh"):
            guard let account = db.accounts.accounts.first(where: { $0.id == parts[1] }) else { throw .notFound }
            return .json(AccountResponse(account: account))

        case ("DELETE", "accounts/*"):
            db.accounts.accounts.removeAll { $0.id == parts[1] }
            return .noContent

        default:
            throw .notFound
        }
    }

    private func apply(_ changes: AccountChanges, to account: inout Account) throws(APIError) {
        if let label = changes.label?.trimmingCharacters(in: .whitespaces), !label.isEmpty { account.label = label }
        if let paused = changes.paused { account.paused = paused }
        if let mail = changes.services?.mail {
            guard var current = account.services.mail else { throw .server(status: 409, code: "not_available", detail: "No mail here.") }
            if mail.send == true, !current.sendAvailable {
                throw .server(status: 409, code: "not_available", detail: "This hub cannot send mail yet.")
            }
            if mail.send == true, let why = current.sendWhy, mail.access != .write {
                throw .server(status: 409, code: "cannot_send", detail: why)
            }
            if let on = mail.on { current.on = on }
            if let paused = mail.paused { current.paused = paused }
            if let access = mail.access { current.access = access }
            if let realtime = mail.realtime { current.realtime = realtime }
            if let send = mail.send { current.send = send }
            if current.access == .write, current.sendWhy != nil { current.sendWhy = nil }
            account.services.mail = current
        }
        if let calendar = changes.services?.calendar {
            guard var current = account.services.calendar else {
                throw .server(status: 409, code: "not_available", detail: "No calendar here.")
            }
            let wantsWrite = calendar.access == .write || calendar.calendars?.contains(where: { $0.write == true }) == true
            if wantsWrite, account.auth == .oauth, current.access == .read {
                throw .server(status: 409, code: "reauthorize", detail: "Sign in again and allow new events.")
            }
            if let on = calendar.on { current.on = on }
            if let paused = calendar.paused { current.paused = paused }
            if let access = calendar.access {
                current.access = access
                if access == .read { for i in current.calendars.indices { current.calendars[i].write = false } }
            }
            for pick in calendar.calendars ?? [] {
                guard let i = current.calendars.firstIndex(where: { $0.id == pick.id }) else { continue }
                if let show = pick.show { current.calendars[i].show = show }
                if let write = pick.write { current.calendars[i].write = write && current.calendars[i].canWrite }
                if pick.isDefault == true {
                    for j in current.calendars.indices { current.calendars[j].isDefault = j == i }
                    current.calendars[i].write = current.calendars[i].canWrite
                }
            }
            if current.on, current.calendars.isEmpty { current.calendars = Self.demoCalendars(for: account.provider) }
            account.services.calendar = current
        }
        if let contacts = changes.services?.contacts {
            guard var current = account.services.contacts else {
                throw .server(status: 409, code: "not_available", detail: "No contacts here.")
            }
            if let on = contacts.on { current.on = on }
            if let paused = contacts.paused { current.paused = paused }
            account.services.contacts = current
        }
        if account.status != .needsSignIn { account.status = account.paused ? .paused : .ok }
    }

    static func services(offered: [AccountService], choices: AccountChoices, calendars: [AccountCalendar], canSend: Bool = false) -> AccountServices {
        var services = AccountServices()
        if offered.contains(.mail) {
            services.mail = AccountMail(on: choices.mail?.on ?? false, access: choices.mail?.access ?? .read, sendAvailable: canSend)
        }
        if offered.contains(.calendar) {
            let on = choices.calendar?.on ?? false
            let access = choices.calendar?.access ?? .read
            services.calendar = AccountCalendars(
                on: on, access: access,
                calendars: on ? calendars.map { var c = $0; c.write = access == .write && c.canWrite && c.write; return c } : [])
        }
        if offered.contains(.contacts) {
            services.contacts = AccountContacts(on: choices.contacts?.on ?? false)
        }
        return services
    }

    static func demoCalendars(for provider: AccountProviderID) -> [AccountCalendar] {
        switch provider {
        case .microsoft:
            [AccountCalendar(id: "AQMkADAw", name: "Calendrier", color: "#0078d4", write: true, canWrite: true)]
        case .google:
            [
                AccountCalendar(id: "primary", name: "Sam Lee", color: "#4285f4", write: true, canWrite: true),
                AccountCalendar(id: "fr.french#holiday@group.v.calendar.google.com", name: "Jours fériés", color: "#0b8043", show: false, canWrite: false),
            ]
        default:
            [AccountCalendar(id: "personal", name: "Personnel", color: "#5856d6", write: true, canWrite: true)]
        }
    }
}

extension String {
    fileprivate var nonEmpty: String? {
        let trimmed = trimmingCharacters(in: .whitespaces)
        return trimmed.isEmpty ? nil : trimmed
    }
}
