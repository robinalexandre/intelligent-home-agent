import Foundation
import HubCore

/// Every destination of the app (DESIGN §3.1, §6 to §9): lists, details, sheets and covers.
/// A feature item never adds a case here: a missing route goes in its report and the merge adds
/// it once (ARCHITECTURE §4.1). Ids are the server's.
enum Route: Hashable, Sendable {
    case today(TodayRoute)
    /// The two hubs of the iPhone tabs (DESIGN §6.1, §7.1).
    case hub(Space)
    case dev(DevRoute)
    case reminders(RemindersRoute)
    case handoffs(HandoffsRoute)
    case tasks(TasksRoute)
    case sessions(SessionsRoute)
    case sport(SportRoute)
    case runner(RunnerRoute)
    case recipes(RecipesRoute)
    case timers(TimersRoute)
    case meals(MealsRoute)
    /// Activité: the long-term goals and this week at a glance (hub-api.md §30). `hub://activity`.
    case activity
    /// Projets: plans of dated steps, and the goals as measured projects (hub-api.md §32).
    case projects(ProjectsRoute)
    /// Veilles: searches and prices followed across sites (hub-api.md §26).
    case watches(WatchesRoute)
    case knowledge(KnowledgeRoute)
    case search(SearchRoute)
    case onboarding(OnboardingRoute)
    case settings(SettingsRoute)
    /// The chat with the assistant (DESIGN §7.13).
    case chat(ChatRoute)
    /// `hub://guide/<id>`: the shell opens a programme or a recipe once it knows the guide's kind.
    case guide(id: String)

    enum Presentation: Hashable, Sendable {
        case push
        case sheet
        /// Full-screen cover on iPhone, its own window on Mac (DESIGN §3.2).
        case cover
    }

    var presentation: Presentation {
        switch self {
        case .today, .hub, .guide: .push
        case .dev(let route): route.presentation
        case .reminders(let route): route.presentation
        case .handoffs(let route): route.presentation
        case .tasks: .push
        case .sessions(let route): route.presentation
        case .sport(let route): route.presentation
        case .runner: .cover
        case .recipes(let route): route.presentation
        case .timers: .sheet
        case .meals(let route): route.presentation
        case .watches, .activity, .projects: .push
        case .knowledge(let route): route.presentation
        case .search: .push
        case .onboarding: .cover
        case .settings(let route): route.presentation
        case .chat(let route): route.presentation
        }
    }
}

enum ChatRoute: Hashable, Sendable {
    /// `hub://chat`: the app's thread.
    case thread
    /// Mac: the list column of "Discussion", the app's thread and the other chats.
    case threads
    /// What waits for the user's go in another chat (WhatsApp, Telegram), answered here (sheet).
    case waiting(thread: String)
    /// `hub://fill`: the fill sheet for the login the assistant asked for, over the chat.
    case fill

    var presentation: Route.Presentation {
        switch self {
        case .waiting, .fill: .sheet
        case .thread, .threads: .push
        }
    }
}

enum TodayRoute: Hashable, Sendable {
    case inbox
    /// "Tout voir" under a section of Aujourd'hui (DESIGN §5).
    case section(TodaySection)
}

enum TodaySection: String, Hashable, Sendable, CaseIterable {
    case attention
    case running
    case news
    case sinceYesterday
    case ready
}

enum DevRoute: Hashable, Sendable {
    case pullRequests
    case pullRequest(id: String)
    case checkSteps(pullRequest: String, check: String)
    /// "Fichiers modifiés": a GitHub PR's files and hunks (hub-api.md §7.1, `dev_pr_files`).
    case pullRequestFiles(id: String)
    case reviews
    case review(id: String)
    case pipelines
    case run(id: String)
    /// `hub://deployment/<id>`: a GitHub deployment waiting for a review (hub-api.md §7.5,
    /// `dev_deployments`), under Pipelines.
    case deployment(id: String)
    case issues
    case issue(id: String)
    /// "Acquitter…" on a PR (sheet).
    case ackPullRequest(id: String)
    /// "Reporter" on a PR: the same sheet, with the date asked for (sheet).
    case snoozePullRequest(id: String)
    /// "Acquitter" on a pipeline run (sheet).
    case ackRun(id: String)
    /// "Mettre de côté…" (sheet).
    case park(pullRequest: String)
    /// "Confier à Claude…" (sheet), from a PR, a run, a review, a reminder or a session (A9).
    case delegate(HandoffDraftRequest.About, mode: HandoffDraftRequest.Mode)
    /// "Envoyer à la session…" (sheet): a failed run, a review comment or a conflict, as the
    /// message for the item's coding session (hub-api.md §8.4).
    case sendToSession(SessionMessageDraftRequest)
    /// `hub://repos`: the accounts and the repositories the dev activity follows (hub-api.md §29),
    /// with what it opens over itself at once, if anything.
    case repos(ReposOpening?)

    var presentation: Route.Presentation {
        switch self {
        case .ackPullRequest, .snoozePullRequest, .ackRun, .park, .delegate, .sendToSession: .sheet
        default: .push
        }
    }
}

/// What the followed repositories screen opens over itself when it appears.
enum ReposOpening: Hashable, Sendable {
    /// `hub://repos/<account>?q=`: an account's repositories to pick from, searched for `query`.
    case pick(account: String, query: String?)
    /// `hub://repos/add?provider=`: a new account, its provider chosen. `signIn` (mock mode only)
    /// starts the sign-in at once, for screenshots.
    case add(provider: String?, signIn: Bool)
}

enum RemindersRoute: Hashable, Sendable {
    /// The same list in Pro and Perso, filtered by space; `nil` on the Mac's "Tout".
    case list(space: Space?)
    case detail(id: String)
    case new(space: Space?)
    case edit(id: String)
    /// "Envoyer à l’assistant…": the reminder as a request in her chat (sheet).
    case sendToAssistant(id: String)

    var presentation: Route.Presentation {
        switch self {
        case .new, .edit, .sendToAssistant: .sheet
        default: .push
        }
    }
}

enum HandoffsRoute: Hashable, Sendable {
    case list
    case detail(id: String)
    case new
    /// "Envoyer à l’assistant…" on a note that names no GitHub repo (sheet).
    case sendToAssistant(id: String)
    /// "Lancer sur un ordinateur…": its computer, now or later (sheet).
    case launch(id: String)
    /// "Relancer avec d'autres réglages…": a run that came back, its scope, repo and branch (sheet).
    case rerun(id: String)
    /// "Copier pour un autre dépôt…": the note again for a second repo (sheet).
    case copyForRepo(id: String)

    var presentation: Route.Presentation {
        switch self {
        case .new, .sendToAssistant, .launch, .rerun, .copyForRepo: .sheet
        default: .push
        }
    }
}

enum TasksRoute: Hashable, Sendable {
    case list
}

enum SessionsRoute: Hashable, Sendable {
    case list
    case search(query: String)
    /// `hub://session/<id>?m=<index>` opens at a message, highlighted once.
    case transcript(id: String, message: Int?)
    case agent(session: String, agent: String)
    /// "Sommaire" (sheet on iPhone, outline column on Mac).
    case outline(id: String)
    /// "Nouvelle session": a computer, a repository, a branch, a mode and the first message (§8.4).
    case newSession
    /// "Droits accordés": the rules, modes and hooks the latest run from the app had (§8.4).
    case rights(id: String)

    var presentation: Route.Presentation {
        switch self {
        case .outline, .newSession: .sheet
        default: .push
        }
    }
}

enum SportRoute: Hashable, Sendable {
    case home
    case programme(guideID: String)
    case exercise(guideID: String, session: Int, exercise: ExerciseRef)
    /// Historique des séances, on a day or on the week that holds it.
    case history(day: LocalDay?, week: Bool)
    /// "Séance faite": the log form for a session done without the runner.
    case newLog(guideID: String?)
    case editLog(id: String)

    var presentation: Route.Presentation {
        switch self {
        case .exercise, .newLog, .editLog: .sheet
        default: .push
        }
    }
}

enum RunnerRoute: Hashable, Sendable {
    /// `hub://workout/<guideId>/<sessionIndex>`.
    case workout(guideID: String, session: Int)
    /// The Bilan, pushed inside the runner's cover.
    case bilan(guideID: String, session: Int)
}

enum RecipesRoute: Hashable, Sendable {
    /// Recettes or Guides: the same screens, by kind (DESIGN §7.7).
    case list(kind: GuideKind)
    case overview(guideID: String)
    case stepper(guideID: String, step: Int?)
    /// "Ingrédients" from the stepper, without leaving the step.
    case checklist(guideID: String)
    /// "Modifier" on a recipe or a guide (sheet).
    case edit(guideID: String)
    /// "Ajouter comme repas" on a recipe (sheet).
    case addMeal(guideID: String)
    /// "Demander à l’assistant" from the list, or from a recipe whose ingredients it starts from (sheet).
    case askAssistant(guideID: String?)

    var presentation: Route.Presentation {
        switch self {
        case .stepper: .cover
        case .checklist, .edit, .addMeal, .askAssistant: .sheet
        default: .push
        }
    }
}

enum TimersRoute: Hashable, Sendable {
    /// `hub://timers`: the Minuteurs sheet.
    case board
    case new
}

enum MealsRoute: Hashable, Sendable {
    enum Capture: String, Hashable, Sendable {
        case photo
        case text
    }

    /// A day of the journal; `nil` is today.
    case day(LocalDay?)
    /// `hub://meals/<date>?new=photo|text`.
    case new(day: LocalDay?, capture: Capture)
    case edit(id: String)
    case correctEstimate(id: String)
    case photo(name: String)

    var presentation: Route.Presentation {
        switch self {
        case .day: .push
        case .new, .edit, .correctEstimate: .sheet
        case .photo: .cover
        }
    }
}

enum ProjectsRoute: Hashable, Sendable {
    /// The projects of a space: its plans, and in Perso the goals.
    case list(space: Space)
    /// One plan's steps; `space` is the list it was opened from.
    case plan(id: String, space: Space)
}

enum WatchesRoute: Hashable, Sendable {
    /// `hub://watches`: every watch, where it stands and its best price now.
    case list
    /// `hub://watch/<id>`: its offers grouped across sites, its sites and its rules.
    case detail(id: String)
}

enum KnowledgeRoute: Hashable, Sendable {
    /// Savoir (Carte and Liste), with the space filter preset by the hub it was opened from.
    case home(space: Space?)
    /// `hub://note/<id>`: a fiche, a sheet over the map on iPhone, the inspector on Mac.
    case note(id: String)

    var presentation: Route.Presentation {
        if case .note = self { return .sheet }
        return .push
    }
}

enum SearchRoute: Hashable, Sendable {
    case home(query: String?)
}

enum OnboardingRoute: Hashable, Sendable {
    case welcome
    /// `hub://pair?host=&code=`.
    case pair(host: String?, code: String?)
    case permissions
    /// "Tu codes ?": following repositories, offered once after pairing on a hub that has them.
    case followRepos
}

enum SettingsRoute: Hashable, Sendable {
    enum Section: String, Hashable, Sendable, CaseIterable {
        case spaces
        /// The hub's optional features, turned off and on for every device (hub-api.md §2.5).
        case features
        /// Every mail, calendar and contacts account the assistant reads (hub-api.md §28).
        case accounts
        case notifications
        case workout
        case meals
        /// What the iPhone and iPad read from Apple Health, type by type (hub-api.md §32).
        case health
        case sessions
        case assistant
        case security
        case devices
        case data
        case appearance
        /// The server's updates: its version, the release waiting, the mode, the install (hub-api.md §24).
        case updates
        case about
    }

    case root
    case section(Section)
    /// "Appairer un appareil": the QR code and link, valid 10 minutes.
    case pairDevice
    /// "En attente d'envoi": the outbox.
    case outbox
    /// "Lieux surveillés": the places the iPhone watches and the tasks waiting for them.
    case places
    /// Réglages › Assistant: the emails the assistant follows up, the home sentinel, the standing approvals.
    case followUps
    case sentinel
    case approvals
    /// `hub://portrait`: what the assistant learned about the user (the portrait, the memory,
    /// the guesses), every change a tap of theirs.
    case portrait
    /// Portrait's long lists in full ("Tout voir"): what is remembered, the guesses checked.
    case portraitFacts
    case portraitGuesses
    /// The assistant's card, opened from the chat's title: its screens, each with what is there now.
    case assistantCard
    /// `hub://dreams`: what the assistant thought about at night.
    case dreams
    /// The assistant's tab (iPhone) and sidebar item (Mac): Portrait, Rêves, Relances, Sentinelle
    /// and Autorisations.
    case assistantHome
    /// The Lieux tab (iPhone) and sidebar item (Mac): the position this iPhone shares, then
    /// the places it watches.
    case placesHome
    /// `hub://mails`, the Mails row of Perso (iPhone) and its sidebar item (Mac): the mail rules,
    /// the sender rules offered, and what they did in the last 30 days.
    case mailsHome
    /// Réglages › Assistant › Envoi des mails: each mailbox's switch, the limits, the sends.
    case mailSend
    /// Réglages › Fonctionnalités › Dépôts suivis: the same screen as `hub://repos`.
    case repos

    var presentation: Route.Presentation {
        if case .root = self { return .sheet }
        return .push
    }
}
