import Foundation
import HubCore
import HubFixtures

/// Everything the mock hub holds, decoded from the fixtures and changed by writes.
struct MockDatabase: Sendable {
    let clock: MockClock
    /// The demo's language: every fixture and sentence of the mock goes through it.
    let words: MockWords
    var reminders: [Reminder] = []
    var reminderGroups: [String] = []
    var handoffs: [Handoff] = []
    var handoffRepos: [String] = []
    var tasks: [AssistantTask] = []
    var dev: DevActivity
    var buildDetail: BuildDetail?
    /// The jobs a check's detail is drawn from: a failed one with its log, a passed one.
    var failedJob: CheckJob?
    var passedJob: CheckJob?
    var sessions: [SessionSummary] = []
    var facets: SessionFacets
    var sessionDetail: SessionDetail?
    var sessionMessages: MessagesPage?
    /// Talking to a session from the app (§8.4): the computers, the queue, the prompts, the rights.
    var sessionsRemote = MockSessionsRemote()
    var guides: [Guide] = []
    /// Guides deleted from the app, by id, until restored (the server keeps them 30 days).
    var trash: [String: Guide] = [:]
    /// Requests to the assistant, by id; each saves a recipe a few seconds after it was sent.
    var assistantRequests: [String: MockAssistantRequest] = [:]
    /// When each recent request to the assistant was sent, for the rate limit.
    var assistantSent: [Date] = []
    var logs: [WorkoutLog] = []
    /// The planned sessions (`GET`/`PUT /workouts/schedule`) and their zone.
    var workoutSlots: [WorkoutSlot] = []
    var workoutZone = "Europe/Paris"
    var meals: [Meal] = []
    /// Meal id → when its estimate was asked for. Estimates finish four seconds later.
    var estimating: [String: Date] = [:]
    /// The day's advice, by day; it stops being `fresh` when the day's meals change.
    var advice: [LocalDay: MealAdvice] = [:]
    /// Day → when its advice was asked for. It is written three seconds later, once no meal of
    /// the day is being estimated.
    var advising: [LocalDay: Date] = [:]
    var uploadedPhotos: [String: Data] = [:]
    var devices: [Device] = []
    var wrongPairings = 0
    var locationZones: [LocationZone] = []
    var locationTasks: [ZoneTask] = []
    var location = LocationState()
    var locationStays: [LocationStay] = []
    var locationHistoryDays = 3
    var lostPhoneHours = 6
    var followUps: [FollowUp] = []
    var followUpSettings = FollowUpSettings(enabled: true, defaultDays: 5)
    var sentinel = SentinelOverview(rules: [])
    var networkDevices: [NetworkDevice] = []
    var autonomy = AutonomyOverview(settings: AutonomySettings(enabled: true, threshold: 3))
    /// The Mails screen (§25): the mail rules, the sender rules offered, and what they did.
    var mailRules = MailRulesPage()
    var mailActivity = MailActivityPage()
    /// The Watches screen (§26): each watch whole, the sites known by name, the limits.
    var watches: [WatchDetail] = []
    var watchSites: [WatchCatalogSite] = []
    var watchLimits = WatchLimits()
    static let watchFixtures = ["watch", "watch-flights", "watch-flat", "watch-coffee", "watch-hotel", "watch-car"]
    /// The "now" the watches' fixtures were written at (the server's demo world).
    static let watchFixturesNow = Instant.parse("2026-12-09T09:00:00Z") ?? Date(timeIntervalSince1970: 0)
    /// The Activity screen (§30): the goals with the progress they were written with, and what
    /// the hub can measure.
    var goals: [Goal] = []
    var goalCatalog = GoalCatalog()
    /// Projects (§33): the plans of dated steps.
    var plans: [ProjectPlan] = []
    /// Sending emails: the mailboxes' switches, the sends, the sends held after their tap.
    var mailSend = MockMailSend()
    /// The Accounts screen (§28): the providers this hub signs in to, the accounts, and the
    /// sign-ins it follows (each read counted: a Microsoft code is typed by the second read).
    var accounts = AccountsPage()
    var accountFlows: [String: (flow: SignInFlow, choices: AccountChoices, reads: Int)] = [:]
    /// The followed repositories (§29): the providers, the accounts, the repositories followed
    /// (each with its own `paused`, the account's added on the way out), what each account
    /// reaches, and the device sign-ins under way.
    var repoProviders: [DevProvider] = []
    var repoAccounts: [DevAccount] = []
    var followedRepos: [FollowedRepo] = []
    var providerRepos: [String: [ProviderRepo]] = [:]
    var signIns: [String: MockSignIn] = [:]
    /// What the assistant learned about the user (§21) and its nights (§22).
    var portrait = PortraitPage()
    var dreams: DreamsPage
    var settings: HubSettings
    var notification: NotificationText?
    /// The `n_…` id `notification` answers for: the Azure DevOps push's, as the fixtures pair them.
    var notificationID: String?
    var graph: KBGraphResponse?
    var noteDetail: KBNoteDetail?
    var notesSource: SourceFreshness
    var counter = 0
    var chat = MockChat()
    /// The Configure sheets the demo serves (Fixtures "feature-settings-*"), as the user changed them.
    var featureSheets: [String: FeatureSheet] = MockServer.demoSheets
    /// The features switched or set up in this run, over the fixture's.
    var featureStates: [String: FeatureState] = [:]
    /// The part the demo's supervisor is adding (§2.9), a step further at each read.
    var serverJob: ServerJob?
    /// The connectors' sign-ins started and not finished, by their state (hub-api.md §2.10).
    var connectorSignIns: [String: ConnectorSignInStart] = [:]
    /// The computers asked to run what the hub signs (Fixtures "handoff-trust").
    var handoffTrust: HandoffTrust = MockServer.demoTrust
    /// The remote browser's exits and site rules (Fixtures "browser-exits").
    var browserExits: BrowserExits = MockServer.demoBrowserExits
    /// The remote browser's page: a password field focused on a demo site.
    var loginField = LoginField(field: .password, origin: "https://www.example.com", site: "example.com")
    /// The page asks a two-factor code (a test sets it; a code fill clears it).
    var loginCode = false
    /// How many logins the demo filled; never what was typed.
    var browserFills = 0
    /// The app and WhatsApp set up and main, Telegram not set up.
    var mainChannels = MainChannels(
        channels: [
            MainChannel(id: "lineup", label: "Lineup", configured: true, main: true),
            MainChannel(id: "whatsapp", label: "WhatsApp", configured: true, main: true),
            MainChannel(
                id: "telegram", label: "Telegram", configured: false, main: false,
                missing: "Il faut TELEGRAM_BOT_TOKEN sur le serveur."),
        ],
        defaultMain: ["whatsapp", "lineup"])

    /// A release waiting on a server that installs by itself: `POST /updates/install` moves its
    /// status one step at each read (MockServer+Updates.swift).
    var updates = ServerUpdates(
        current: "1.5.6",
        latest: ServerRelease(
            version: "1.5.7", publishedAt: Date(timeIntervalSince1970: 1_796_000_000),
            notes: ["Les mises à jour se choisissent dans l’app.", "Des réponses plus rapides."]),
        installable: true, checkedAt: Date(timeIntervalSince1970: 1_796_000_000))

    let targets = MealTargets(proteinG: Band(low: 100, high: 125), kcal: Band(low: 2300, high: 2500))
    var moments: [String: String] {
        ["breakfast": "Petit-déjeuner", "lunch": "Déjeuner", "snack": "Goûter", "aperitif": "Apéritif", "dinner": "Dîner"]
            .mapValues { words($0) }
    }

    init(clock: MockClock, empty: Bool, words: MockWords = .asWritten) {
        self.clock = clock
        self.words = words
        func load<T: Decodable>(_ name: String, as type: T.Type) -> T? {
            guard let data = try? Fixtures.data(name), let text = String(data: data, encoding: .utf8) else { return nil }
            let shifted = words.json(clock.shift(json: text))
            do {
                return try HubJSON.decoder().decode(type, from: Data(shifted.utf8))
            } catch {
                assertionFailure("Fixture \(name).json does not decode as \(type): \(error)")
                return nil
            }
        }
        // The watches' fixtures were written on their own day: their instants move from it.
        func loadWatches<T: Decodable>(_ name: String, as type: T.Type) -> T? {
            guard let data = try? Fixtures.data(name), let text = String(data: data, encoding: .utf8) else { return nil }
            let shifted = words.json(clock.shift(instants: text, since: Self.watchFixturesNow))
            do {
                return try HubJSON.decoder().decode(type, from: Data(shifted.utf8))
            } catch {
                assertionFailure("Fixture \(name).json does not decode as \(type): \(error)")
                return nil
            }
        }

        dev = load("dev", as: DevActivity.self) ?? DevActivity()
        facets = load("sessions-facets", as: SessionFacets.self) ?? SessionFacets()
        settings = load("settings", as: HubSettings.self) ?? HubSettings(proGroups: ["work"], timezone: "Europe/Paris")
        devices = (load("devices", as: DevicesResponse.self)?.devices ?? []).map(Self.named)
        locationZones = load("location-zones", as: LocationZonesResponse.self)?.zones ?? []
        locationTasks = load("location-tasks", as: ZoneTasksResponse.self)?.tasks ?? []
        locationStays = load("location-history", as: LocationHistoryPage.self)?.stays ?? []
        locationHistoryDays = load("location-history-settings", as: LocationHistorySettings.self)?.historyDays ?? 3
        followUpSettings = load("followups-settings", as: FollowUpSettings.self) ?? FollowUpSettings(enabled: true, defaultDays: 5)
        sentinel = load("sentinel", as: SentinelOverview.self) ?? SentinelOverview(rules: [])
        autonomy = load("autonomy", as: AutonomyOverview.self) ?? AutonomyOverview(settings: AutonomySettings(enabled: true, threshold: 3))
        mailRules = load("mail-automations-rules", as: MailRulesPage.self) ?? MailRulesPage()
        mailActivity = load("mail-automations-activity", as: MailActivityPage.self) ?? MailActivityPage()
        let watchPage = loadWatches("watches", as: WatchesPage.self)
        watchSites = watchPage?.sites ?? []
        watchLimits = watchPage?.limits ?? WatchLimits()
        let goalsPage = try? Fixtures.decode(GoalsPage.self, from: "goals")
        goals = empty ? [] : (goalsPage?.goals ?? [])
        goalCatalog = goalsPage?.catalog ?? GoalCatalog()
        plans = empty ? [] : (try? Fixtures.decode(ProjectsPage.self, from: "projects"))?.plans ?? []
        mailSend.accounts = load("mail-send-accounts", as: MailSendAccounts.self) ?? MailSendAccounts()
        mailSend.activity = load("mail-send-activity", as: MailSendActivity.self) ?? MailSendActivity()
        accounts = load("accounts", as: AccountsPage.self) ?? AccountsPage()
        let accountsPage = load("dev-accounts", as: DevAccountsPage.self)
        repoProviders = accountsPage?.providers ?? []
        repoAccounts = accountsPage?.accounts ?? []
        followedRepos = load("dev-repos", as: FollowedReposPage.self)?.repos ?? []
        providerRepos = Self.seedProviderRepos(github: load("dev-account-repos", as: ProviderReposPage.self)?.repos ?? [])
        portrait = load(empty ? "portrait-empty" : "portrait", as: PortraitPage.self) ?? PortraitPage()
        dreams = load(empty ? "dreams-empty" : "dreams", as: DreamsPage.self)
            ?? DreamsPage(today: LocalDay(clock.today) ?? LocalDay(year: 2026, month: 11, day: 26))
        notification = load("notification", as: NotificationText.self)
        notificationID = load("push-alert-work", as: PushPayloadIDs.self)?.hub.n
        let reminderList = load("reminders", as: RemindersResponse.self)
        notesSource = reminderList?.sources.notes
            ?? SourceFreshness(refreshedAt: clock.now, refreshedBy: "startup", stale: false)
        for index in mainChannels.channels.indices {
            mainChannels.channels[index].missing = mainChannels.channels[index].missing.map { words($0) }
        }

        guard !empty else {
            dev.prs = []
            dev.reviews = []
            dev.builds = []
            dev.issues = []
            dev.recent = []
            graph = load("kb-graph", as: KBGraphResponse.self).map { response in
                var copy = response
                copy.graph.nodes = []
                copy.graph.links = []
                copy.graph.similar = []
                copy.graph.clusters = []
                copy.graph.counts = KBCounts(notes: 0, links: 0, similar: 0, dangling: 0, skipped: 0)
                return copy
            }
            facets = SessionFacets(repos: [], machines: facets.machines, indexedSince: facets.indexedSince, sessions: 0)
            sentinel.alerts = []
            autonomy.grants = []
            autonomy.counting = []
            autonomy.declined = []
            mailRules = MailRulesPage()
            mailActivity = MailActivityPage()
            mailSend.activity = MailSendActivity()
            accounts.accounts = []
            repoAccounts = []
            followedRepos = []
            return
        }

        watches = Self.watchFixtures.compactMap { loadWatches($0, as: WatchResponse.self)?.watch }
        reminders = reminderList?.reminders ?? []
        reminderGroups = reminderList?.groups ?? []
        let handoffList = load("handoffs", as: HandoffsResponse.self)
        handoffs = handoffList?.handoffs ?? []
        handoffRepos = handoffList?.repos ?? []
        tasks = load("tasks", as: TasksResponse.self)?.tasks ?? []
        followUps = load("followups", as: FollowUpsResponse.self)?.followups ?? []
        networkDevices = load("sentinel-devices", as: NetworkDevicesResponse.self)?.devices ?? []
        buildDetail = load("dev-build", as: BuildDetail.self)
        failedJob = load("dev-check-job", as: CheckJob.self)
        passedJob = load("dev-check-job-passed", as: CheckJob.self)
        sessions = load("sessions", as: SessionsPage.self)?.sessions ?? []
        sessionDetail = load("session", as: SessionDetail.self)
        sessionMessages = load("session-messages", as: MessagesPage.self)
        sessionsRemote = .demo(machines: Set(sessions.map(\.machine)).sorted())
        if let open = sessions.first(where: \.open) {
            sessionsRemote.rights[open.id] = SessionRightsReport(
                sessionID: open.id, machine: open.machine, commandID: "rc_0123456789abcdef", reportedAt: open.lastAt,
                rights: MockSessionsRemote.demoRights())
        }
        guides = ["guide-workout", "guide-recipe", "guide-steps"].compactMap { load($0, as: GuideResponse.self)?.guide }
        graph = load("kb-graph", as: KBGraphResponse.self)
        noteDetail = load("kb-note", as: KBNoteDetail.self)
        logs = Self.seedLogs(guides: guides, clock: clock, words: words)
        workoutSlots = [Self.soonSlot(clock: clock)]
        meals = Self.seedMeals(clock: clock, words: words)
        settleOnNow()
        estimating = meals.filter { $0.estimate == nil && $0.date.description == clock.today }
            .reduce(into: [:]) { $0[$1.id] = Date() }
        seedAdvice()
        seedChat { name in
            (try? Fixtures.data(name)).flatMap { String(data: $0, encoding: .utf8) }
                .map { Data(words.json(clock.shift(json: $0)).utf8) }
        }
        seedEmailToSend()
    }

    /// Moving the fixtures shifts local stamps by whole days, so at 08:00 today's 15:02 handoff and
    /// 12:40 lunch would lie in the future, and at 23:00 the 16:30 reminder would still be `later`.
    /// This puts back what depends on the hour. At `Fixtures.now` it changes nothing.
    mutating func settleOnNow() {
        let clock = self.clock
        settleSchedules()
        for index in handoffs.indices {
            handoffs[index].date = handoffs[index].date.map(clock.notAfterNow)
            handoffs[index].started = handoffs[index].started.map(clock.notAfterNow)
            handoffs[index].ended = handoffs[index].ended.map(clock.notAfterNow)
        }
        meals.removeAll { ($0.createdAt ?? .distantPast) > clock.now }
    }

    /// The hub reads `state` and `next` against now on every answer; so does the mock, so a
    /// reminder due at 18:00 is due at 18:01 and a task whose time has passed moves to its next run.
    mutating func settleSchedules() {
        for index in reminders.indices { clock.settle(&reminders[index]) }
        for index in tasks.indices { clock.settle(&tasks[index]) }
    }

    mutating func tick() {
        counter += 1
        settleSchedules()
        finishEstimates()
        finishAdvice()
        finishAssistantRequests()
        finishChatTurns()
        finishHeldSends()
        advanceRemote()
    }

    /// A fresh `rev`, a fresh id: stable across runs so tests can rely on them.
    mutating func nextHex(_ length: Int = 12) -> String {
        counter += 1
        var value = UInt64(counter) &* 0x9E37_79B9_7F4A_7C15
        var text = ""
        while text.count < length {
            value = value &* 6_364_136_223_846_793_005 &+ 1_442_695_040_888_963_407
            text += String(format: "%016llx", value)
        }
        return String(text.prefix(length))
    }

    /// Builds a model from a dictionary, through the same decoder as an answer. The mock lives
    /// outside `HubCore`, so this is how it creates values whose memberwise init is internal.
    static func make<T: Decodable>(_ type: T.Type, _ object: [String: Any?]) -> T? {
        let cleaned = object.mapValues { $0 ?? NSNull() }
        guard let data = try? JSONSerialization.data(withJSONObject: cleaned) else { return nil }
        return try? HubJSON.decoder().decode(type, from: data)
    }

    mutating func touchNotes(by reason: String = "write") {
        notesSource.refreshedAt = clock.now
        notesSource.refreshedBy = reason
        notesSource.commit = nextHex(7)
    }
}

/// The notification id of a push payload fixture.
private struct PushPayloadIDs: Decodable {
    struct Hub: Decodable { var n: String }
    var hub: Hub
}

// MARK: Seeds: eight weeks of workouts and ten days of meals, the same on every run

extension MockDatabase {
    static func seedLogs(guides: [Guide], clock: MockClock, words: MockWords = .asWritten) -> [WorkoutLog] {
        guard let workout = guides.first(where: { $0.kind == .workout }), !workout.sessions.isEmpty else { return [] }
        let sessions = workout.sessions
        // Days back from today on which a session was done, newest first: about 2.5 a week.
        let daysBack = [2, 5, 7, 9, 12, 14, 16, 19, 23, 26, 28, 30, 33, 35, 37, 40, 44, 47, 49, 51, 54]
        var logs: [WorkoutLog] = []
        for (index, back) in daysBack.enumerated() {
            let session = sessions[index % sessions.count]
            let day = clock.day(clock.today, plus: -back)
            let startHour = index % 3 == 0 ? "07:15" : "18:40"
            guard let start = clock.date(local: "\(day) \(startHour)") else { continue }
            let duration = 1500 + (index % 5) * 180
            let feeling = [4, 3, 5, 4, 2, 4, 3][index % 7]
            let circuits: [LogCircuit] = session.circuits.map { circuit in
                let full = index % 6 != 4
                let done = full ? circuit.rounds : max(1, circuit.rounds - 1)
                return LogCircuit(
                    name: circuit.name, roundsDone: done, roundsPlanned: circuit.rounds,
                    exercises: circuit.exercises.map { exercise in
                        let efforts = circuit.rounds > 1
                            ? (1...done).map { round in
                                LogEffort(round: round, rpe: min(10, 5 + round + (index % 3) - 1),
                                       note: round == done && index % 4 == 0 ? words("dernier tour difficile") : "")
                            }
                            : []
                        return LogExercise(
                            name: exercise.name, reps: exercise.reps, load: exercise.load, done: true, efforts: efforts)
                    })
            }
            let log = make(
                WorkoutLog.self,
                [
                    "id": String(format: "%012x", 0xA1B2_C3D4_E5F6 - index * 7919),
                    "guide_id": workout.id, "guide_title": workout.title,
                    "source": index % 5 == 3 ? "later" : "timer", "session": session.name,
                    "started_at": Instant.format(start),
                    "finished_at": Instant.format(start.addingTimeInterval(TimeInterval(duration))),
                    "duration_seconds": duration, "completed": index % 6 != 4, "feeling": feeling,
                    "notes": index == 0 ? words("Bonne énergie, charge à monter sur le squat.") : "",
                    "circuits": (try? JSONSerialization.jsonObject(with: HubJSON.encoder().encode(circuits))) ?? [],
                    "logged_at": Instant.format(start.addingTimeInterval(TimeInterval(duration + 60))),
                    "day": day, "time": startHour, "space": "perso",
                ])
            if let log { logs.append(log) }
        }
        return logs
    }

    static func seedMeals(clock: MockClock, words: MockWords = .asWritten) -> [Meal] {
        let photos = [
            "lunch": "ff1ca948ad686740fc3d717d2f61f3a68f5b89bc9a765c058ed69bffd24a45d8.jpg",
            "breakfast": "c35f0bd153c48d8c40e7d027e8981eb4c885faebf63ae8bd60a3558538a836af.jpg",
        ]
        typealias Seed = (moment: String, time: String, text: String, protein: Double, kcal: Double, photo: String?)
        let today: [Seed] = [
            ("breakfast", "07:40", "Skyr, flocons d'avoine, une banane et du café", 24, 430, photos["breakfast"]),
            ("lunch", "12:40", "Poulet rôti, riz complet et haricots verts", 40, 750, photos["lunch"]),
            ("snack", "15:10", "Une pomme et une poignée d'amandes", 0, 0, nil),
        ]
        let rotation: [[Seed]] = [
            [("breakfast", "07:30", "Œufs brouillés et pain complet", 21, 420, nil),
             ("lunch", "12:30", "Salade de lentilles, feta et tomates", 28, 610, nil),
             ("dinner", "19:45", "Saumon, patate douce et brocolis", 36, 680, nil)],
            [("breakfast", "08:00", "Fromage blanc, granola et myrtilles", 22, 390, nil),
             ("lunch", "13:00", "Curry de lentilles corail et riz", 24, 720, nil),
             ("aperitif", "19:00", "Houmous et bâtonnets de carotte", 7, 260, nil),
             ("dinner", "20:30", "Omelette aux champignons, salade verte", 26, 520, nil)],
            [("breakfast", "07:50", "Porridge au lait et beurre de cacahuète", 18, 480, nil),
             ("lunch", "12:45", "Wrap au thon et crudités", 30, 590, nil),
             ("snack", "16:30", "Yaourt grec et miel", 15, 210, nil),
             ("dinner", "20:00", "Pâtes complètes, sauce tomate et boulettes", 34, 820, nil)],
        ]
        var meals: [Meal] = []
        func add(_ seed: Seed, day: String, estimated: Bool, failed: Bool = false, index: Int) {
            guard let created = clock.date(local: "\(day) \(seed.time)") else { return }
            var estimate: [String: Any]? = nil
            if failed {
                estimate = nil
            } else if estimated {
                estimate = [
                    "protein_g": seed.protein, "kcal": seed.kcal, "fat_g": (seed.kcal * 0.3 / 9).rounded(),
                    "carbs_g": (seed.kcal * 0.45 / 4).rounded(), "comment": words("Portion moyenne estimée."),
                    "at": Instant.format(created.addingTimeInterval(240)), "by": "assistant",
                ]
            }
            let meal = make(
                Meal.self,
                [
                    "id": String(format: "%012x", 0x5EED_0000_0000 + index * 104_729),
                    "date": day, "time": seed.time, "moment": seed.moment, "text": words(seed.text),
                    "photo": seed.photo ?? "", "estimate": estimate,
                    "created_at": Instant.format(created), "space": "perso",
                ])
            if let meal { meals.append(meal) }
        }
        var index = 0
        for seed in today {
            add(seed, day: clock.today, estimated: seed.moment != "snack", index: index)
            index += 1
        }
        for back in 1...9 {
            let day = clock.day(clock.today, plus: -back)
            for seed in rotation[back % rotation.count] {
                add(seed, day: day, estimated: true, failed: back == 3 && seed.moment == "dinner", index: index)
                index += 1
            }
        }
        return meals
    }

    mutating func finishEstimates() {
        let wall = Date()
        var days: Set<LocalDay> = []
        for (id, since) in estimating where wall.timeIntervalSince(since) >= 4 {
            estimating[id] = nil
            guard let index = meals.firstIndex(where: { $0.id == id }) else { continue }
            days.insert(meals[index].date)
            let length = Double(max(12, words.original(of: meals[index].text).count))
            meals[index].estimate = Self.make(
                MealEstimate.self,
                [
                    "protein_g": (length * 0.35).rounded(), "kcal": (length * 6.5).rounded(),
                    "fat_g": (length * 0.25).rounded(), "carbs_g": (length * 0.8).rounded(),
                    "comment": words("Estimation à partir de la description."), "at": Instant.format(clock.now), "by": "assistant",
                ])
        }
        for day in days { mealsChanged(on: day) }
    }
}

// MARK: The day's advice (API §9.2), as the hub makes it

extension MockDatabase {
    func settled(_ day: LocalDay) -> Bool {
        !meals.contains { $0.date == day && estimating[$0.id] != nil }
    }

    /// The day's meals changed: its advice is outdated, and a new one starts once nothing is
    /// being estimated (an estimate landing calls this again).
    mutating func mealsChanged(on day: LocalDay) {
        advice[day]?.fresh = false
        adviseSoon(day)
    }

    /// `false` on a day without meals or with one still being estimated.
    @discardableResult
    mutating func adviseSoon(_ day: LocalDay) -> Bool {
        guard meals.contains(where: { $0.date == day }), settled(day) else { return false }
        advising[day] = Date()
        return true
    }

    mutating func finishAdvice() {
        let wall = Date()
        for (day, since) in advising where wall.timeIntervalSince(since) >= 3 {
            advising[day] = nil
            guard settled(day) else { continue }
            let dayMeals = meals.filter { $0.date == day }
            guard !dayMeals.isEmpty else { continue }
            advice[day] = makeAdvice(for: dayMeals, on: day, at: clock.now)
        }
    }

    /// Past days get theirs as made the evening after; today's was made at lunch, so the
    /// meals noted since outdate it.
    mutating func seedAdvice() {
        let byDay = Dictionary(grouping: meals, by: \.date)
        for (day, dayMeals) in byDay {
            let isToday = day.description == clock.today
            let counted = isToday ? dayMeals.filter { $0.estimate != nil } : dayMeals
            let at = clock.date(local: clock.notAfterNow(isToday ? "\(day) 13:15" : "\(day) 21:30")) ?? clock.now
            var made = makeAdvice(for: counted, on: day, at: at)
            made.fresh = counted.count == dayMeals.count && settled(day)
            advice[day] = made
        }
    }

    /// A plausible advice from the day's figures and what its meals say, in the demo's language.
    func makeAdvice(for dayMeals: [Meal], on day: LocalDay, at: Date) -> MealAdvice {
        let protein = dayMeals.compactMap(\.estimate).reduce(0) { $0 + $1.proteinG }
        let kcal = dayMeals.compactMap(\.estimate).reduce(0) { $0 + $1.kcal }
        let said = dayMeals.map { self.words.original(of: $0.text).lowercased() }.joined(separator: " ")
        let vegetables = ["légume", "haricot", "brocoli", "salade", "carotte", "courgette", "tomate", "crudité"]
            .filter { said.contains($0) }.count
        let isToday = day.description == clock.today
        let missing = max(0, targets.proteinG.low - protein)
        let recipe = guides.first { $0.kind == .recipe }
            .map { MealAdvice.RecipeLink(id: $0.id, title: $0.title) }
        typealias Suggestion = MealAdvice.Suggestion

        if missing <= 5, kcal <= targets.kcal.high, vegetables >= 2 {
            return MealAdvice(
                balanced: true, headline: words("Journée équilibrée"),
                summary: words("Les protéines sont dans la cible, avec des légumes à plusieurs repas et des féculents complets. Rien à changer."),
                at: at)
        }
        if isToday {
            return MealAdvice(
                balanced: false,
                headline: words("Il manque encore %@ de protéines", MockDatabase.grams(missing)),
                summary: words("Le petit-déjeuner et le déjeuner sont solides. Pour finir dans la cible, mise sur un dîner riche en protéines avec des légumes."),
                suggestions: [
                    Suggestion(text: words("Un skyr ou un fromage blanc à la collation, environ 15 g de protéines")),
                    Suggestion(text: words("Une belle portion de légumes verts au dîner")),
                    recipe.map { Suggestion(text: words("Ce soir, une portion de %@", $0.title.lowercased()), recipe: $0) },
                ].compactMap { $0 },
                at: at)
        }
        if kcal > targets.kcal.high {
            return MealAdvice(
                balanced: false, headline: words("Un peu au-dessus en énergie"),
                summary: words("Les protéines suivent, mais le dîner et l’apéritif ont fait monter les calories."),
                suggestions: [
                    Suggestion(text: words("Des crudités à la place des biscuits apéritifs")),
                    Suggestion(text: words("Une demi-portion de féculents au dîner")),
                ],
                at: at)
        }
        return MealAdvice(
            balanced: false, headline: words(vegetables >= 2 ? "Un peu juste en protéines" : "Peu de légumes et des protéines un peu justes"),
            summary: words("La journée reste sous les %@ de protéines. Le petit-déjeuner pouvait en apporter davantage.", MockDatabase.grams(targets.proteinG.low)),
            suggestions: [
                Suggestion(text: words("Deux œufs ou un skyr au petit-déjeuner")),
                vegetables >= 2 ? nil : Suggestion(text: words("Des légumes au déjeuner et au dîner")),
                recipe.map { Suggestion(text: words("Une portion de %@ au déjeuner", $0.title.lowercased()), recipe: $0) },
            ].compactMap { $0 },
            at: at)
    }

    private static func grams(_ value: Double) -> String {
        "\(Int(value.rounded())) g"
    }

    /// The fixtures' own device is an "iPhone Duo"; the demo on an iPad simulator calls it "iPad".
    private static func named(_ device: Device) -> Device {
        guard device.isMe, device.name == "iPhone Duo",
            ProcessInfo.processInfo.environment["SIMULATOR_MODEL_IDENTIFIER"]?.hasPrefix("iPad") == true
        else { return device }
        var renamed = device
        renamed.name = "iPad"
        return renamed
    }
}
