---
name: Lineup
colors:
  tint: "#5856D6"
  tint-dark: "#7D7AFF"
  status-attention: "#FF3B30"
  status-pending: "#FFCC00"
  status-ok: "#34C759"
  phase-work-start: "#FF7A1A"
  phase-work-end: "#FF375F"
  phase-rest-start: "#30D5C8"
  phase-rest-end: "#0A84FF"
  runner-background: "#0B0C10"
typography:
  ui: "SF Pro"
  numerals: "SF Pro Rounded"
  code: "SF Mono"
rounded:
  sm: 8
  md: 12
  lg: 16
  xl: 22
spacing:
  unit: 4
---

# Design System: Lineup (iPhone, iPhone Duo and Mac)

One native SwiftUI app for iPhone (iPhone Duo included, §19) and Mac that replaces the three Claude Code panes (dev
activity, reminders and handoffs, session history) and the Guides PWA. This file is the
definitive design spec. The API it talks to is in `docs/hub-api.md`, the code structure in
`apple/ARCHITECTURE.md`.

Everything here is English except UI copy, which is quoted in French (tutoiement, as in the
PWA) exactly as it ships. The app also ships in English, Spanish and Simplified Chinese, following the device's language
(ARCHITECTURE §11); the English words are the web app's where both say the same thing. No
emoji appears in the UI: icons are SF Symbols.

Status: a spec, not yet rendered. Hex values and sizes are exact starting values and must
be checked on the Simulator in light, dark and at a large Dynamic Type size before a
screen is called done.

Name **Lineup** (product and display name), bundle id `org.example.lineup`. "Hub"
survives only in code names (`HubKit`, `HubCore`, `HubDesign`, the `hub://` URL scheme,
the `/hub/v1` API). Minimum OS: iOS 27.0, macOS 27.0, built with the iOS 27.2 SDK
(Xcode 27.2), which iPhone Duo needs (§19).
The iPad runs the iPhone app (`TARGETED_DEVICE_FAMILY` 1,2, every orientation) with the
Mac's arrangement, a sidebar then one area: the tabs show as a system sidebar
(`.sidebarAdaptable`, the person can fold it into a tab bar), and the area is the tab's
`AdaptivePanes`, a list with its item beside it from 600 pt of width (§19.3). The iPhone,
the Duo included, keeps its tab bar. Réglages opens in a page sheet, wide enough for both
of its panes.

## 1. Overview

**Mode: Operate.** Sam opens the app to answer "what needs me now?" and to do one thing
fast: acknowledge a PR, close a reminder, log a meal, start a workout. Familiar system
patterns win. The expressive budget is spent in five places only: the Today sentence, the
workout ring, the meal gauges, the cooking stepper and the knowledge map (§7.12).

Principles:

1. **Two seconds to the answer.** Today opens on one sentence and at most five rows.
2. **Everything is an item with a state and a next action.** One row grammar (`ItemRow`)
   serves PRs, runs, issues, reminders, handoffs, sessions, search results, widgets, the
   menu bar and the command palette. Meals, workout logs and timers are objects, so they
   are cards, not rows.
3. **Status is never colour alone.** Every state has a symbol and a word.
4. **Freshness is visible and calm.** Each source says when and by whom it was refreshed.
   Stale is amber and factual.
5. **Writes feel instant and can be undone.** Optimistic UI, an outbox when offline, an
   undo toast instead of "are you sure?" wherever the action can be reversed. Dialogs only
   for what cannot be undone or leaves the app (merge, approve, rerun, deleting a handoff
   that runs by itself).
6. **Fully native.** No web view. Markdown, transcripts, charts, timers and camera are
   native components.
7. **Timers live outside the app.** Workout phases and kitchen timers are Live Activities
   and scheduled notifications, so a locked phone still rings.

Anti-goals: charts on the home screen, custom navigation, gradient emoji badges, hand-made
glass, a feature on the Mac that the iPhone lacks.

Usage scenes: Mac window beside the terminal, keyboard only, a glance at the menu bar.
iPhone in one hand between two things, lock screen first. Gym: phone on the floor, locked
half the time, sweaty fingers. Kitchen: phone propped up, several timers, floury hands.

## 2. Spaces: Pro, Perso, Tout

### 2.1 Rule

The server computes `space` for every item (`space_of`, see `docs/hub-api.md` §3), so
iPhone, Mac, widgets and pushes agree. First match wins:

| # | Item | Space |
|---|---|---|
| 1 | An explicit `space: pro` or `space: perso` front-matter key | That value |
| 2 | Pull request, review request, pipeline run, issue, session (every repo, lineup included) | Pro |
| 3 | Handoff (any) | Pro |
| 4 | Reminder with `where`, or `machine`, or a `group` in the "Groupes Pro" setting (seeded with `Work`) | Pro |
| 5 | Assistant task (`assistant/tasks`), programme, workout log, recipe, guide, meal, timer | Perso |
| 6 | Any other reminder | Perso |

The reminder and handoff forms always write `space:` explicitly (picker prefilled from the
current scope). A reminder or an assistant task has "Déplacer vers Pro" or "Déplacer vers
Perso" in its context menu, which writes the key. PRs, runs, issues, sessions and handoffs
written from a repo have no such action.

### 2.2 The switch

Spaces are **places** (two tabs, two sidebar groups) and a **scope** on the shared
screens. The tab bar and the sidebar never change with the scope.

- `ScopePicker`: a system segmented control "Tout | Pro | Perso".
  - iPhone: in the navigation bar of Aujourd'hui and under the search field of Recherche.
  - Mac: in the toolbar. It scopes Aujourd'hui, search, the palette and the menu bar
    extra. In Pro scope the PERSO sidebar group collapses, and the reverse. The sidebar
    never reorders.
- The scope is remembered (per device). The setting "Au lancement" offers Tout, Pro,
  Perso, or "Le dernier utilisé" (default).
- **Cross-space dot.** When the scope hides something urgent in the other space (a red
  PR, a ringing timer, a due reminder), the hidden segment carries a 6 pt dot.
  VoiceOver: "Pro, 2 éléments à traiter."
- **Space marker** in Tout: a 6 pt filled square (Pro) or circle (Perso) in
  `secondaryLabel`, next to the age. Shape carries the meaning. Label: "Pro" / "Perso".
- **Focus filter** (`SetFocusFilterIntent`, "Espace affiché") is the only automatic scope
  change. A Work Focus sets Pro and silences Perso notifications, a personal Focus does
  the reverse. No schedule rule, no location rule (the position Lineup sends the hub,
  Réglages › Appareils › Position, never changes the scope).
- A deep link (notification, widget, Live Activity) to an item outside the current scope
  opens it anyway and leaves the scope unchanged.

### 2.3 Identity per space

One tint for the whole app (indigo). The Perso side gets warmth without a second theme:
SF Rounded for Perso screen titles and numbers, and a soft orange wash under the large
title of Perso root screens (`wash.perso`, §12.1). Pro screens are flat and use SF Mono
for refs. Nothing else differs.

## 3. Information architecture and navigation

### 3.1 iPhone

`TabView`, five tabs at most, each with its own `NavigationStack` (the stack of each tab is
kept when switching tabs). Five is what the bar holds: with more, the system folds the last
ones under its own "Autre" tab, whose bar stacks above the tab's own. `Router.Tab.shown` gives
the tabs a hub gets, and a test checks that no combination of the hub's features exceeds five.
Pro and Perso show only while the hub serves one of the places of their hub (`HubCapabilities
.offers(Space)`); the Mac drops the sidebar section the same way. A link or a route into a
space the hub serves nothing of lands on Aujourd'hui instead (`Router.leave(hidden:)`), its
screen pushed there: the feature-off screen, which says so and leads to the hub's features.

| Tab | SF Symbol | Root content |
|---|---|---|
| **Aujourd'hui** | `tray.full` | The sentence and the inbox, scoped. Badge = "À traiter" count in the launch scope |
| **Assistant** (the name set on the hub) | `sparkles` | While the hub serves `chat`: the conversation with the assistant (§7.13), whose title (the assistant's initial and name, a chevron, a dot when something waits) opens the assistant's card, as a contact's in a messaging app: "Ce qu'il sait de toi" (Portrait), "Ses nuits" (Rêves), Relances, "Ce qu'il surveille" (Sentinelle), "Ce qu'il fait seul" (Autorisations), each with a one-line summary from the page it opens, and "Parler avec Siri" (on Mac too, where the chat is the detail column). The card opens above the chat and each screen above the card, on the tab's own path: one Back leads to the card, then one to the chat. The card is a list (`Route.isList`): on the open Duo it takes the list pane, Back to the chat in its bar, and the screen it opens shows beside it. The title's VoiceOver label is "Fiche de <name>", its value "Quelque chose t'attend" while the dot shows. Otherwise what the assistant knows of you and does by herself: Portrait, Rêves, Relances, Sentinelle, Autorisations (the screens of Réglages › Assistant, §9.3). Shown while the hub serves the chat or one of those screens |
| **Pro** | `chevron.left.forwardslash.chevron.right` | Hub list: Pull requests, Revues demandées, Pipelines, Issues, Rappels, Handoffs, Sessions, Savoir |
| **Perso** | `figure.run` | Hero card, then Sport, Journal alimentaire, Recettes, Guides, Rappels, Tâches de l’assistant, Savoir, Veilles, Mails, Lieux. Veilles (`hub://watches`, while the hub serves `watches`): each watch's best price, its change and its new offers, a watch opening on its offers grouped across sites (plain text, links that open in the browser), its sites and rules, with Modifier, Mettre en pause and Supprimer in its menu; on Mac an item of the Perso group. Mails (`hub://mails`, while the hub serves `mail_automations`): the offers, the rules with their switch and Supprimer, and 30 days of activity with Annuler; on Mac an item of the Perso group. Lieux: "Position" (this iPhone's location sharing), then the places it watches with their tasks (Lieux surveillés); every way in (`hub://places`, a notification, a launch argument, a route revealed from outside) lands there, one Back leading to Perso |
| **Recherche** | `magnifyingglass` (system search tab role) | One field over everything, scope-aware |

```
TabView
├─ Aujourd'hui                       scope Tout | Pro | Perso
├─ Assistant                          the chat → its card
│   ├─ Portrait: what it knows of you today (a new portrait to read, ton portrait, retenu sur toi, tes habitudes)
│   ├─ Rêves: its nights, dated (cette nuit, nuit de … à …: the dream, a proposal, appris sur toi, an idea)
│   ├─ Relances
│   ├─ Sentinelle
│   └─ Autorisations
├─ Pro
│   ├─ Pull requests  → PR detail → (check steps)
│   ├─ Revues demandées → Review detail
│   ├─ Pipelines → Run detail
│   ├─ Issues → Issue detail
│   ├─ Rappels → Reminder detail / form
│   ├─ Handoffs → Handoff detail / form
│   ├─ Sessions → Transcript → (sub-agent transcript)
│   └─ Savoir (Carte ⇄ Liste) → [sheet] Fiche → Fiche        (same screen from Perso)
├─ Perso
│   ├─ Sport → Programme → Exercise sheet | Runner (cover) → Bilan | Log form ; Historique
│   ├─ Journal alimentaire → Day → Meal sheet | Photo viewer
│   ├─ Recettes → Recipe → Stepper (cover)
│   ├─ Guides → Guide → Stepper (cover)
│   ├─ Rappels
│   ├─ Tâches de l’assistant
│   ├─ Savoir
│   └─ Lieux                          Position ; Maison, the spots, the app's places → place / task sheet
└─ Recherche
```

The assistant sits in the bar, right after Aujourd'hui, because it is used daily; Lieux, used
to set things up, is the last row of Perso. Réglages keeps the same screens where they were
(Réglages › Assistant, Réglages › Appareils), so either path leads to them. Recherche keeps the
system search role, on the trailing edge. A new tab takes the place of one of these five,
never a sixth: a sixth would send the last ones under the system's "Autre" list, with two bars
stacked and its own Back.

On iPhone Duo the same tree holds in both poses; what changes is where the bars sit and
when a list and its detail show side by side (§19).

- Root screens have large titles that collapse on scroll. Deeper screens are inline.
  Edge-swipe back is never overridden.
- **Now bar** (`tabViewBottomAccessory`): shown on every tab only while something is
  live (a workout run, a cooking stepper, one or more timers). See §7.9.
- **Compose**: a toolbar `plus` menu on Aujourd'hui, on the two hubs and as Home Screen
  quick actions: "Nouveau rappel", "Photo du repas", "Noter un repas", "Séance faite",
  "Nouveau handoff", "Nouveau minuteur". The Pro hub lists only the Pro entries, the
  Perso hub only the Perso ones. iOS shows at most four Home Screen quick actions, so
  they are "Nouveau rappel", "Photo du repas", "Séance faite" and "Nouveau handoff";
  "Noter un repas" and "Nouveau minuteur" stay in the menu. While the device is not
  paired, an entry that writes to the hub shows a toast instead of its form, with the
  banner's sentence (§9.2): "Cet appareil n’est pas encore appairé." on a device that never
  was, "Cet appareil n’est plus appairé." after a `401`; "Nouveau minuteur" is local and
  still opens.
- **Réglages**: `gearshape` toolbar button on Aujourd'hui, presented as a sheet.

### 3.2 Modality (both platforms)

| Presentation | Used for |
|---|---|
| Push | Every list to detail step |
| Sheet (medium + large detents) | Create and edit forms (reminder, handoff, meal, log), effort rating, exercise sheet, ack, park, "Confier à Claude", Minuteurs, transcript outline, Réglages |
| Full-screen cover (Mac: own window) | Workout runner and Bilan, cooking stepper, photo viewer, onboarding |
| Confirmation dialog | Merge, approve, rerun, stop a series, end a session, delete a self-running handoff, unpair |
| Undo toast | Every reversible write (done, ack, park, delete of a note, meal or log) |
| Inline banner under the nav bar | Offline, stale, unpaired, source errors |

Forms: "Annuler" leading, "Enregistrer" trailing. Swipe-to-dismiss on a dirty form asks
"Abandonner les modifications ?" (Abandonner / Continuer la saisie).
Not yet: SwiftUI has no hook for a refused swipe, so a dirty form only blocks the swipe
(`interactiveDismissDisabled`) and "Annuler" asks. The question on the swipe needs a shared
HubDesign bridge to the sheet's `presentationControllerDidAttemptToDismiss`, for every form.

### 3.3 Mac

`NavigationSplitView` with the sidebar (220 pt) and one column right of it. The list fills
that column until it opens an item; the item then shows beside it, the list narrowing to
360 pt and the item taking the rest. No column ever stands empty ("Rien de sélectionné"
never takes half the window). Savoir always fills the column: it holds its own Liste,
Carte and fiche (§7.12.3).
Unified toolbar: `ScopePicker`, refresh, search field, `plus` menu, inspector toggle.

```
┌ Sidebar ────────────┬ List ─────────────────────────┬ Detail ───────────────────────┐
│ Aujourd'hui      7  │ Pull requests                 │ widgets #412                  │
│ PRO                 │ À TRAITER (2)                 │ fix(deps): bump foo           │
│ Pull requests    2  │ ● #412 fix(deps)… CI à réparer│ fix/deps → main               │
│ Revues demandées 1  │ ● #398 feat(x)…   Conflit     │ ┌ CI à réparer. ───────────┐  │
│ Pipelines           │ À RELIRE (1)                  │ └──────────────────────────┘  │
│ Issues           3  │ ◐ #77 chore…      Jane · 2 h  │ CI   ✗ build  ✓ lint  ◌ e2e   │
│ Rappels          1  │ EN ATTENTE DES AUTRES (5)     │ Votes  Jane ✓                 │
│ Handoffs         1  │ ○ #401 …  En attente de revue │ Nouveautés (3)                │
│ Sessions            │                               │ Description                   │
│ PERSO               │                               │                               │
│ Sport               │                               │ [Fusionner] [Acquitter] [⋯]   │
│ Journal alimentaire │                               │                               │
│ Recettes            │                               │                               │
│ Guides              │                               │                               │
│ Rappels          2  │                               │                               │
│ Tâches de Sam       │                               │                               │
│ ───────────────     │                               │                               │
│ Minuteurs    04:12  │                               │                               │
│ À jour · 14:32      │                               │                               │
└─────────────────────┴───────────────────────────────┴───────────────────────────────┘
```

- "Savoir" (§7.12) is one more sidebar item directly under "Aujourd'hui", above the PRO
  group, with no count. "Assistant" and "Lieux" follow it, no count either: the list column
  holds the assistant's three screens (each opens in the detail) or the places with their tasks.
- Sidebar counts mean "needs you", never totals. Nothing pending shows no number.
- "Minuteurs" appears at the sidebar foot only while a timer runs. The last line is the
  sync status ("À jour · 14:32", "Hors ligne · données de 14:32").
- The detail pane shows together what the iPhone splits into pushes (above 900 pt, the
  PR detail puts CI and Nouveautés side by side).
- The transcript, a recipe, the workout runner (480 × 720, fixed ratio, can float on
  top) and the cooking stepper can open in their own window (`openWindow`,
  double-click).
- Settings is the standard `Settings` scene (⌘,) with tabs matching §9.3.
- Every row action exists in the context menu and in the menu bar menus (Fichier,
  Édition, Présentation, Aller, Élément). Nothing depends on hover.

### 3.4 Keyboard map (Mac, and hardware keyboards on iPhone and iPad)

Single-letter keys act only when a list has focus, never while a text field does.

| Keys | Action |
|---|---|
| ⌘K | Command palette |
| ⌘1 / ⌘2 / ⌘3 | Scope Tout / Pro / Perso |
| ⌘T | Aujourd'hui |
| ⌘F | Find in the current list or transcript. ⇧⌘F global search |
| ⌘N | New item for the current section (reminder in Rappels, handoff in Handoffs, meal in Journal). ⇧⌘N opens the compose menu |
| ⌘R | Refresh (GitHub and the config repo; Azure DevOps excluded, §4.4) |
| ↑ ↓ or J K | Move in the list. → or Return opens, ← returns to the list |
| Space | Peek: unfold the row in place |
| E | Fait / Lu (the row's primary clearing action) |
| A | Acquitter (PR, pipeline) |
| P | Mettre de côté / Reprendre (park) |
| S | Reporter (snooze a reminder; ack until a date for a PR) |
| O or ⌘↩ | Open in the browser |
| ⌘C | Copy link. ⌥⌘C copy as prompt |
| ⌘⌫ | Delete, with undo toast |
| ⌘Z | Undo the last write while its toast is alive |
| ⌥⌘I | Inspector. ⌥⌘0 transcript outline |
| ⌘, | Réglages |
| Runner: Space | Pause / Reprendre, or "Fait" on a reps step |
| Runner: ← → | Previous / next step. 1 to 9 and 0 rate the effort (0 = 10). Esc = "Fin" |
| Stepper: ← → | Previous / next step |
| ⌃⌥Space (configurable) | Global hotkey: the menu bar popover with its field focused |

The keys of the knowledge map (orbit, zoom, fly-to, neighbours) are in §7.12.6.

### 3.5 Command palette (⌘K on Mac, the engine of Recherche on iPhone)

Centred panel, 640 pt wide, one field, grouped results, fully keyboard driven. Focus is
trapped and restored on close.

- **Empty query**: "À traiter" (top five inbox rows), "Récents", "Actions".
- **Typed query**: fuzzy match over cached items (PR numbers, titles, repos, reminders,
  handoffs, programmes, recipes, guides, session titles) and verbs.
- **Verbs** (verb first): "Nouveau rappel…", "Noter un repas…", "Démarrer une séance…",
  "Lancer un minuteur… 8 min", "Chercher dans les sessions…", "Aller à Pipelines",
  "Passer en Pro", "Actualiser".
- **Item then action**: Return opens. ⌘Return lists the item's actions (Acquitter,
  Reporter, Confier à Claude, Copier le prompt, Ouvrir dans le navigateur).
- **Inline reminder parsing**: "rappel appeler le comptable demain 9h" prefills title,
  date and time. A preview line shows what was understood ("Rappel · demain 9 h 00 ·
  Appeler le comptable") before Return saves it.
- Prefixes: `#412` jumps to a PR, `>` restricts to actions, `@repo` filters by repo.

### 3.6 Deep links

`hub://pr/<id>`, `hub://review/<id>` (a review request, API §11.2), `hub://run/<id>`,
`hub://issue/<id>`, `hub://reminder/<id>`, `hub://handoff/<id>`, `hub://session/<id>?m=<index>`, `hub://guide/<id>`,
`hub://log/<id>` (a logged session, in its log form §7.6; the assistant's `add_workout_session` link),
`hub://workout/<guideId>/<sessionIndex>`, `hub://meals/<date>?new=photo|text`,
`hub://timers`, `hub://note/<id>` (a fiche of Savoir, §7.12),
`hub://portrait` (what the assistant knows of you) and `hub://dreams` (its nights), both
under the assistant's tab (§3.1), `hub://places` (Lieux: the last row of Perso on iPhone,
its sidebar item on Mac, `/places` on the web),
`hub://repos` (the followed repositories; `hub://repos/<account>?q=` opens an account's
repositories to pick from, `hub://repos/add?provider=` a new account),
`hub://pair?host=<host>&code=<code>`.

Each one but `pair` is also a universal link, the one the assistant sends:
`https://<host>/lineup/<kind>/<rest>?<query>` opens the same screen in the app, and the web
app elsewhere (ARCHITECTURE §7.1).

## 4. Shared grammar

### 4.1 `ItemRow`

Three densities: `compact` (Mac lists, widgets, 28 or 36 pt), `regular` (iPhone, 60 pt
minimum), `expanded` (unfolded).

```
[status glyph]  Title, semibold when unread (1 line Mac, 2 lines iPhone)   [age]
                context: ref · what it waits for · who                    [space marker]
```

- **Unread**: a 6 pt tint dot before the title.
- **Context line** always says what the item waits for, in French.
- **Trailing meta**: relative age in caption with monospaced digits ("2 h", "hier"), or
  a countdown.
- **Unfold** (Space on Mac, chevron tap or long-press peek on iPhone): the two or three
  latest change lines and the primary action buttons, without leaving the list.
- At accessibility text sizes the row stacks: glyph and title, then context, then meta.

### 4.2 Status vocabulary

| State | Symbol | Colour token | Used for |
|---|---|---|---|
| Needs you | `exclamationmark.circle.fill` | `status.attention` | Conflict, CI to fix, changes requested, CI to requeue, unread human comment, failed run, handoff waiting or failed, due reminder |
| Pending | `clock.fill` (waiting) or `arrow.triangle.2.circlepath` (running) | `status.pending` | Review requested from Sam, running pipeline, updated issue |
| Ready | `checkmark.circle.fill` | `status.ok` | Mergeable, CI green, done |
| Acknowledged | `bell.slash.fill` | `status.quiet` | Acked until it changes |
| Quiet | `circle`, or `moon.fill` when parked | `status.quiet` | Waiting for others, parked, upcoming, final |
| As last seen | The state's symbol drawn in outline (non-fill variant) | Same colour at 60% | Azure DevOps rows past the stale threshold, `stale` builds |

### 4.3 Row actions

Swipe on iPhone, key on Mac, and always also in the context menu and as VoiceOver custom
actions. A full swipe triggers the first action.

| Item | Leading swipe | Trailing swipe |
|---|---|---|
| PR needing attention | Acquitter (A) | Reporter (S), Mettre de côté (P) |
| PR, other | Lu (E); "Marquer comme lu" in Aujourd'hui | Mettre de côté, Ne plus suivre |
| Review request | Ouvrir (O) | Confier à Claude |
| Pipeline run | Acquitter; "Marquer comme lu" when it succeeded (Nouveautés) | Relancer (dialog) |
| Issue | Lu; "Marquer comme lu" in Aujourd'hui | Ne plus suivre |
| Reminder, one-off | Fait (E) | Reporter, Supprimer |
| Reminder, repeating | Fait pour aujourd'hui | Reporter, Arrêter (dialog) |
| Reminder, past | Restaurer | Supprimer |
| Handoff, open | Terminer | Répondre (if it waits for an answer), Annuler |
| Handoff, done or cancelled | Restaurer | Supprimer |
| The assistant task | Passer aujourd'hui | Annuler |
| Session | Copier la commande de reprise | Créer un handoff |
| Workout log | Modifier | Supprimer |
| Meal | Modifier | Supprimer |
| Timer | Pause / Reprendre | Annuler |

### 4.4 Undo, confirmation, freshness

- **`UndoToast`**: capsule above the tab bar and the Now bar, "Rappel terminé ·
  Annuler", 5 s. The write is delayed until the toast expires or the app leaves the
  foreground, so undo costs nothing. ⌘Z does the same on Mac.
- **Confirmation dialog** names the object: "Fusionner #412 dans main ?" (Fusionner
  (squash) / Annuler).
- **`FreshnessChip`** in list headers and footers, one per source:
  "GitHub · il y a 4 min", "Azure DevOps · PC, il y a 3 h". Tapping shows a popover with the
  exact time and computer.
- **Azure DevOps** is never refreshed from the app. Popover text: "Les PR Azure DevOps ne sont
  lisibles que depuis le PC Work. L'app montre le dernier état qu'il a envoyé."
  Pull to refresh and ⌘R refresh the rest and toast "Actualisé. Azure DevOps se met à jour
  depuis le PC."

| Source | Plain | Amber chip (`exclamationmark.triangle`) | Banner |
|---|---|---|---|
| GitHub | under 30 min | 30 min to 2 h | over 2 h: "GitHub n'a pas été actualisé depuis 2 h." + Réessayer |
| Azure DevOps | under 4 h | 4 h to 24 h | over 24 h: "Le PC n'a pas synchronisé depuis 2 jours. Ces PR ont pu changer." Rows use the "as last seen" glyph |
| Rappels, handoffs | under 15 min | 15 min to 2 h | over 2 h, same wording as GitHub with "Rappels et handoffs" |
| Sessions | per computer, footer only: "mac · il y a 5 min · windows · il y a 3 j" | | |

Other chip suffixes: "· actualisation ralentie (batterie)" when `low_power`, and a
yellow chip "La veille des PR a rencontré une erreur" with a detail popover when the
source reports errors.

## 5. Aujourd'hui

**Layout (iPhone).** `ScopePicker` in the navigation bar. Kicker: the date in lower case
("jeudi 26 novembre", footnote, secondary). Then the **sentence**, in large title bold
(SF Rounded in Perso scope):

| Count | Sentence | Second line (subheadline, secondary) |
|---|---|---|
| 0 | "Rien ne t'attend." | "Dernière vérification à 14:32." then, if any, "Prochain rappel demain à 9 h." |
| 1 | "Une chose t'attend." | none |
| n | "3 choses t'attendent." | none |

The count animates with a numeric transition. The same sentence is used by the small
widget and the menu bar popover.

Sections follow, in a plain `List`, each shown only when non-empty, in this order unless
the device has its own (below):

1. **En cours**: the running workout, cooking stepper or timers (one tall row with a
   countdown, same data as the Now bar), running pipelines with a live elapsed time,
   handoffs running on a computer.
2. **Hero** (Perso and Tout scopes): the `PersoHero` card, §7.1.
3. **À traiter**: at most five rows, then "Tout voir (8)" which pushes the full list.
   Order by severity, then age:
   1. handoffs with status `needs-you` or `failed`;
   2. PRs needing attention;
   3. failed pipeline runs, not acknowledged;
   4. review requests;
   5. due reminders;
   6. open plain handoffs written on another computer.
4. **Nouveautés**: unread changes that need no action (a vote, CI went green, an issue
   comment, a finished run, "L’assistant a estimé tes repas"). Every PR (merged and closed
   ones included), issue and run row carries "Marquer comme lu" (`envelope.open`): the
   leading swipe and E, the context menu, a button at the row's end on the web; a run is
   read by its ack. While the section lists one, its header ends with "Tout marquer lu"
   (plain tint text; in the toolbar of its "Tout voir"): every such row in scope leaves at
   once behind "Nouveautés marquées comme lues · Annuler", then one
   `POST /dev/news/read` names exactly those rows, so what arrives meanwhile stays unread.
   A handoff's run keeps its own "Terminer".
5. **Depuis hier** (Pro and Tout scopes, before 11:00 only): PRs merged or closed and
   items newly commented since the last visit.
6. **Aujourd'hui**: reminders due later today with their time, the meal line
   ("2 repas · 64 g prot" with two mini gauges and a `camera.fill` button), the last
   workout ("Dernière séance : mardi · Séance A"), tasks the assistant runs today.
7. **Reprendre** (Pro and Tout scopes): the three most recent interactive sessions
   (title, repo, "il y a 2 h · mac").
8. **Prêt** (collapsed by default): "2 PR prêtes à fusionner", "1 issue mise à jour".

Footer: one `FreshnessChip` per source in scope.

**Order of the sections.** The order above is the default. "Réorganiser les sections"
(`arrow.up.arrow.down`, in the bar's overflow menu on iPhone, in the toolbar on Mac) opens
a sheet titled "Ordre des sections" for the scope on screen ("Aujourd'hui · Pro"): every
section the scope can show, empty or not, in a list always in edit mode on iPhone (drag
handles) and dragged by the row on Mac, which also shows a `line.3.horizontal` hint and
"Monter" / "Descendre" in the row's menu. Each row but "À traiter" has a switch to hide its
section ("À traiter" reads "Toujours affichée": the sentence counts its rows). The hero is
named "Carte Perso" there. Changes apply at once; "OK" closes, and "Rétablir l'ordre par
défaut" (disabled while nothing changed) brings back this order with every section shown.
The order is kept per device and per scope; an empty section keeps its place, and a
section added by a later version shows at its default place. VoiceOver: each switch is
named after its section and carries "Monter" and "Descendre" as actions.

**Mac.** The same sections in the list column. The detail column shows the selected
item, so the inbox is cleared with J/K and E/A/S without the mouse.

**States.** First load: skeleton rows (§10). A failing source shows one quiet row in its
section ("Pull requests indisponibles · Réessayer") and the other sections render
normally. Unpaired or offline: banner (§10).

## 6. Pro screens

### 6.1 Pro hub (iPhone tab root)

Large title "Pro". Inset grouped list. Each row: symbol, label, live summary, count.

| Row | Symbol | Summary examples |
|---|---|---|
| Pull requests | `arrow.triangle.pull` | "2 à traiter · 5 en attente" |
| Revues demandées | `eye` | "3 PR attendent ta revue" |
| Pipelines | `bolt.horizontal` | "1 en cours" / "Dernier : réussi il y a 20 min" |
| Issues | `smallcircle.filled.circle` | "2 mises à jour" |
| Rappels | `bell` | "1 maintenant · 4 à venir" |
| Handoffs | `arrow.left.arrow.right` | "1 à toi · 2 ouverts" |
| Sessions | `text.bubble` | "Dernière : lineup, il y a 1 h" |
| Savoir | `point.3.connected.trianglepath.dotted` | "262 fiches · 11 groupes" (§7.12; opens with the space filter on Pro) |
| Dépôts suivis | `folder.badge.gearshape` | "Les dépôts que ton hub suit, et pour quoi"; only on a hub at API level 4 with `dev` (hub-api.md §29). `hub://repos`, also in Réglages › Fonctionnalités: per account (GitHub, GitLab, Azure DevOps) its switches (suivre, tous les dépôts, permettre des actions, off by default) and its repositories, each opening what it is followed for; "Ajouter un compte" signs in with a code shown large, or takes a token in a secure field, sent once |

Footer: freshness chips for GitHub and Work.

### 6.2 Pull requests (list)

Sections, in this order, collapsible, state remembered:

| Section | Rule |
|---|---|
| **À traiter** | `waiting` is a conflict fix, a CI fix, changes from us or CI to requeue; or conflicts; or an unread comment from a human. Excludes parked, acknowledged and already reviewed PRs |
| **À relire** | The review requests |
| **En attente des autres** | Every other open PR |
| **Approuvées, en attente de fusion** | Reviewed PRs, or `waiting` is the merge. Header: "3 prêtes à fusionner" in green |
| **De côté** | Parked. Collapsed. Shows the reason |
| **Fusionnées ou fermées récemment** | Up to 8 per repo, 7 days. Collapsed |

- Inside a section, rows are grouped by repo (sticky sub-header in monospaced caption)
  in merge order. A stacked PR is indented one level with `arrow.turn.down.right` and
  "après #398".
- Row: status glyph, title, context "`widgets #412` · CI à réparer · 2 approbations",
  age. Azure DevOps rows carry a small "Azure DevOps" capsule. Acknowledged rows are dimmed with
  `bell.slash.fill` and "jusqu'au 28 nov.".
- Filters (Mac toolbar menu, iPhone toolbar `line.3.horizontal.decrease` menu): Hôte
  (GitHub / Azure DevOps), Dépôt, "Non lues seulement".

**Waiting phrases**

| `waiting_code` | Copy | Tone |
|---|---|---|
| `conflict_fix` | "Conflit à résoudre" | attention |
| `ci_requeue` | "CI à relancer" | attention |
| `ci_fix` | "CI à réparer" | attention |
| `changes_from_us` | "Modifications demandées" | attention |
| `merge_first` | "Attend la fusion de #398" | quiet |
| `ci` | "CI en cours" | pending |
| `review` | "En attente de revue" | quiet |
| `review_then_ci_requeue` | "En attente de revue, puis CI à relancer" | quiet |
| `merge` | "Prête à fusionner" | ok |
| `merged`, `completed` | "Fusionnée" | quiet |
| `closed` / `abandoned` | "Fermée" / "Abandonnée" | quiet |

**States.** No PR at all: "Aucune PR suivie." with "Les PR ouvertes avec Claude Code
apparaissent ici." A section filter with nothing: "Aucune PR à traiter."

### 6.3 PR detail

Inline title "`widgets #412`" (monospaced). The PR is marked read 1.5 s after the screen
appears; unread rows then fade from semibold to regular.

1. **Header**: title (title2, semibold), branches "`fix/deps → main`" (monospaced,
   middle truncation), host capsule, note ("ouverte par toi"), stacking link
   "après #398".
2. **State card**: one sentence, the largest text on the screen (title2): "CI à
   réparer." Then, when they apply: "Conflit avec main.", "Acquittée jusqu'au 2 déc. ·
   rappel créé" with "Réactiver", "De côté depuis le 20 nov. · en attente d'une
   décision" with "Reprendre".
3. **Nouveautés** (only when there are unread changes): one row per change with a
   symbol (`text.bubble` comment, `hand.thumbsup` vote, `arrow.right` status,
   `checkmark.seal` check). A comment shows the author, a "(bot)" tag, the file path in
   monospaced and the text as plain quoted text. Third-party text is never rendered as
   markdown and links in it are not live.
4. **CI**: a summary line ("CI échouée · 1 optionnelle échouée"), then a `CheckRow` per
   check: mark (`checkmark.circle.fill` passed, `xmark.circle.fill` failed,
   `arrow.triangle.2.circlepath` running, `minus.circle` skipped, `circle.dotted`
   queued, `clock.badge.exclamationmark` expired), name, "requise" or "optionnelle",
   trailing "Relancer" or a link. A failed check unfolds "Étapes en échec" with error
   lines in monospaced, selectable.
5. **Votes**: reviewer and vote in words ("a approuvé", "a approuvé avec suggestions",
   "attend l'auteur", "a refusé", "modifications demandées").
6. **Description**: first 40 lines, "Afficher tout". Selectable.
7. **Infos**: "suivie depuis le…", "vérifiée il y a…".

**Action bar** (bottom toolbar on iPhone, toolbar on Mac):

- Primary, by state: "Fusionner" when mergeable (waiting is the merge, no conflict);
  "Approuver" on a review request; otherwise "Acquitter" when it needs attention, else
  "Ouvrir".
- Menu: Approuver, Relancer la CI, Acquitter, Acquitter avec une date, une note ou un
  rappel…, Réactiver, Mettre de côté… / Reprendre,
  Confier à Claude… (Diagnostiquer avec Claude… when the CI is red), Copier le prompt,
  Ouvrir dans le navigateur, Copier le lien, Tout acquitter pour ce dépôt, Ne plus suivre.

**Red CI.** A failed or broken check, an optional one too, makes the CI red, whatever
else the PR waits for (an ack, a conflict, a review). An open PR with a red CI always
offers "Diagnostiquer avec Claude…" (`sparkles`): a row under its checks in the CI
section, with "Claude cherche pourquoi la CI échoue, puis corrige et pousse sur la
branche de la PR, ou te fait seulement un rapport : tu choisis."; the menu's entry in
place of "Confier à Claude…"; the row's swipe and context menu; and Today's row for a
PR whose reason is the CI to fix (or a review request that also says "CI en échec").
It opens *Confier à Claude* with the mode `diagnose`.

**Send to the session** (`paperplane`, with the hub's `dev_to_session`, API §8.5). A
failed check, a person's comment in Nouveautés, the conflict line and a failed run (its
menu, its row) each offer "Envoyer à la session". The sheet shows the message the hub
wrote from what it already has (the failed job and the end of its log, the comment with
its file and lines, the base branch), editable, and where it goes: the PR's session (title
· computer), else "Nouvelle session sur <computer>" in the repo's folder on the PR's
branch, else why no computer can take it. Nothing leaves before "Envoyer"; one key per
text, so a double tap queues once. A device paired with a browser's code sees why it
cannot send.

**Fichiers modifiés** (`doc.text.magnifyingglass`, with the hub's `dev_pr_files`, API §7.1;
GitHub PRs only). A row under the CI, with the file count once read, pushes the files
screen: one card per file (status mark and word, path in monospaced, "avant : …" for a
rename, "+3 −2" in the diff colours), unfolding to its hunks. A short PR (3 files or
fewer) opens unfolded. A hunk shows its `@@` header, then its lines in monospaced,
scrolled sideways, with the old and new line numbers the app counts from the header;
added lines tinted green, removed red, each read as "Ligne 12 ajoutée" by VoiceOver. A
binary or too large file says GitHub shows no diff; a cut file or list says the rest is
on GitHub, with "Ouvrir sur GitHub" under the list. Pull to refresh, "Recharger les
fichiers" in the toolbar. On an open PR, with `dev_to_session` too, each hunk offers
"Expliquer" and "Demander…" (a short sheet for the question, then "Continuer"): both open
*Envoyer à la session* with the topic `hunk`, which names the file and its lines, quotes
the question, and says the session answers in plan mode and changes nothing; the message
is sent with the draft's `permission_mode`. A push since the files were read
(`409 head_moved`) says "La PR a reçu un push depuis : recharge ses fichiers." with
"Recharger les fichiers".

**Conversation** (with the hub's `dev_pr_actions`, API §7.4; GitHub PRs only). A section
under "Fichiers modifiés", read again when the PR moves: "Cette PR est un brouillon." when
it is one, then the threads in the order they started. A review thread opens with its
place in monospaced ("src/a.py, ligne 12 · obsolète"), then its comments, replies indented;
a conversation comment stands alone. Each comment: author (semibold), "bot", relative time,
the text as plain quoted lines (never markdown, links not live), its reaction counts as
small capsules ("👍 2", read "Pouce levé : 2"). Where the server may act (`can_act`):
"Répondre" under a review thread, "Commenter" and "Réagir à la PR" under the list, and a
`face.smiling` menu on each comment with GitHub's eight reactions, each read by its name.
Without it: "Lecture seule : les actions sur GitHub sont coupées sur le serveur." The comment
sheet ("Commenter sur GitHub", "Répondre sur GitHub") names what it answers, holds the text
(10 000 characters at most) and "Publier"; its footnote says it is posted on GitHub as you,
at commit `3f9c012`, and refused if a push comes in between. One key per text. A push in
between (`409 head_moved`) says inline "La PR a reçu un push entre-temps : rien n’a été
fait. Regarde-la de nouveau.", reloads the conversation, and a reply or a comment takes the
new commit for another try; a reaction or a menu action says it in a toast. On the files
screen of an open PR, a line's numbers (tinted) and its context menu offer "Commenter cette
ligne": the new line number, or a removed line's old number on the left side, at the files'
head commit. Every success shows a toast and reads the conversation and the list again.

**Ready, draft, close, reopen.** On an open PR where the server may act, the menu gains a
section: "Marquer prête pour revue" (`eye`) on a draft, else "Repasser en brouillon"
(`pencil.circle`), then "Fermer la PR" (`xmark.circle`, destructive). A PR closed lately
without being merged offers "Rouvrir la PR" in its `ellipsis` menu. Each asks first, the
dialog naming the PR and the commit: "Fermer widgets #412 sans la fusionner, au commit
3f9c012 ?"

**Sheets**

- *Acquitter*: optional "Jusqu'au" date, optional note, toggle "Créer aussi un rappel".

**Two ways to acknowledge, each named for what it does.** "Acquitter" (`bell.slash`)
acknowledges at once, with an undo toast: the PR or run stops asking until something
changes. The sheet above opens from "Acquitter avec une date, une note ou un rappel…"
(`bell.badge.slash`) on a PR, and "Acquitter avec une note…" on a pipeline run, whose
sheet has the note only. Never two entries that differ by an ellipsis alone: the menus
of the PR and run details, and the palette's actions (⌘Return), use these words.
- *Mettre de côté*: one field "Pourquoi ?" (optional).
- *Confier à Claude*, top to bottom:
  1. **Ce que Claude fera**: one inline choice, each option a sentence that says what
     Claude will do with a footnote line under it. There is no separate mode or scope:
     each option stands for the scope sent (API §6.2), the mode comes from the entry
     point ("Diagnostiquer avec Claude…" gives `diagnose`, "Confier à Claude…" `fix` on
     a PR that needs attention, else `review`; `diagnose` for a run, `review` for a
     review request, `continue` for a reminder or a session), except "Relire et poster
     la revue", always `review`.

     | Option | Scope | Offered for |
     |---|---|---|
     | Seulement regarder et me faire un rapport | `read` | all |
     | Relire et poster la revue sur la PR | `review` | PR, review request |
     | Corriger sur l'ordinateur, sans rien pousser ("Avancer…" for a reminder or a session) | `edit` | all |
     | Corriger et pousser sur la branche de la PR (PR) / Corriger et ouvrir une PR | `push` | all |
     | Agir en production | `ops` | all but a review request |

     Picked first: "Corriger et pousser sur la branche de la PR" for a PR to fix or
     diagnose (red CI); "Avancer…, sans rien pousser" for a reminder or a session;
     "Seulement regarder…" otherwise (a code read, someone else's PR, a failed run whose
     branch is often the main one). Footnote: "Le serveur nettoie le texte des PR avant
     de l'écrire dans la note."
  2. **Où le lancer**: one segmented choice "Sur" Mac | PC | Assistant (Mac first), the
     launch right under it, always visible:
     - Mac or PC: "Lancer tout seul" and "Lancer sur Mac" (`play.fill`, prominent) or,
       when it does not run by itself, "Créer le handoff pour Mac". Footnote, when it
       runs by itself: Lineup signs the note.
     - Assistant: no toggle; "Envoyer à l’assistant" (`paperplane.fill`, prominent)
       writes the note at once (not through the outbox, no computer named) and sends it
       to the assistant (§6.6), the sheet closing on "L’assistant lance le job …".
       Footnote "L’assistant lance aussitôt un job de code sur ce dépôt, dans la portée
       choisie. Son rapport arrive dans le chat."
     - The assistant is never hidden. Where the hub would refuse it
       (`POST /handoffs/{id}/assistant`), its segment is greyed and a line under the
       choice says why: "L’assistant ne travaille que sur un dépôt GitHub
       (propriétaire/nom) : ce travail n'en nomme pas. Lance-le sur un ordinateur." (a
       pipeline run, an Azure DevOps PR, a draft without a GitHub repo) or "L’assistant
       n'agit jamais en production : lance-le sur un ordinateur." ("Agir en
       production"). Chosen anyway, "Envoyer à l’assistant" stays disabled with that
       line. While the draft loads, the assistant is open but the launch waits for the
       text, like the computers'.
     The toolbar keeps "Annuler" only.
  3. The generated text, editable, its steps written for the option picked; then
     "Copier le prompt". PR data is sanitised by the server before it enters the text.
- *Approuver / Fusionner / Relancer*: confirmation dialog naming the PR and target.
- *Prête pour revue / Brouillon / Fermer / Rouvrir*: confirmation dialog naming the PR and
  its head commit (7 characters); "Fermer la PR" is destructive.

**Azure DevOps PRs.** Approuver, Fusionner and Relancer are hidden in v1 (§18): they appear
neither in the action bar, nor in the menu, nor as a swipe. A caption says "Depuis le
PC Azure DevOps ou Azure DevOps uniquement." and "Ouvrir dans Azure DevOps" takes the
primary slot. Lu, Acquitter, Mettre de côté and Ne plus suivre work (they only write to
the sync repo). Under the header: "Azure DevOps · vu par le PC il y a 3 h."

### 6.4 Revues demandées, Pipelines, Issues

- **Revues demandées**: grouped by repo. Row: title, context "`widgets #77` · Jane",
  age. Detail: a reduced PR detail (description, link) with "Approuver" (GitHub only),
  "Suivre cette PR", "Confier la revue à Claude…". Empty: "Aucune revue demandée."
- **Pipelines**: grouped by repo, capped per repo by the server. Row: status glyph,
  pipeline name, context "`main` · push · 4 min 12 · <commit title>". Status words: "en
  file", "en cours", "réussi", "réussi avec avertissements" (partially succeeded),
  "échoué", "annulé". A running row shows an indeterminate bar and a live elapsed time.
  A stale row uses the "as last seen" glyph and "vu pour la dernière fois à 14:02".
  Detail: status, pipeline, branch, trigger ("manuel" / "push"), commit, duration,
  "demandé par", then steps grouped by job with a state mark; failed steps unfold their
  error lines. Actions: Relancer (dialog), Acquitter, Acquitter avec une note… (§6.3),
  Diagnostiquer avec Claude…, Ouvrir. Empty: "Aucun pipeline récent."
- **Déploiements en attente** (with the hub's `dev_deployments`, API §7.5; GitHub only): a
  section at the top of Pipelines while some run waits on a protected environment. Row:
  attention glyph when the user may review it (else waiting), "deploy #31", context
  "`widgets` · `main` · Attend ta revue · production" ("Attend la revue de jane, team:ops"
  when the user is not a reviewer), age. Detail (`hub://deployment/<id>`): "Ce déploiement
  attend ta revue." (or who it waits for), "Lancé il y a 12 min"; "Environnements", each with
  "Tu peux le relire" or "Relecteurs : …" and "minuterie de 5 min"; Infos (pipeline, branch,
  commit as `3f9c012 · title`, trigger, "Lancé par"); caption "GitHub seulement : les
  approbations d’Azure DevOps ne sont pas lues." Where the user may review and the server
  may act: "Approuver" (prominent) in the bar, "Refuser" (destructive) in the menu, each
  opening a sheet that is itself the confirmation: "Approuver widgets · deploy vers
  production, au commit 3f9c012 ?", an optional comment (1 000 characters), the footnote
  "Envoyé à GitHub à ton nom. Refusé si un push arrive entre-temps." It sends the head shown
  and the environments the user may review, one key per text. Refusals are said inline: a
  push in between, "Ce déploiement n’attend plus…", "Tu n’es pas relecteur…" naming who is,
  actions off on the server. A success shows "Déploiement vers production approuvé" (or
  refusé) and reads the list again. Not a reviewer: who may, no action. `can_act` false: "Les
  actions sur GitHub sont coupées sur le serveur : relis-le sur GitHub."
- **Issues** (GitHub only): grouped by repo. Row: title, context "`acme/widgets#9` ·
  3 commentaires", labels as small capsules, unread dot. Change lines: "nouveau
  commentaire de Jane", "fermée (non planifiée)", "rouverte", "étiquette bug". Detail:
  state chip ("ouverte", "fermée (terminée)", "fermée (non planifiée)"), labels, change
  lines, "Ouvrir sur GitHub", "Ne plus suivre". Section header menu: "Ne plus suivre ce
  dépôt" (dialog). Empty: "Aucune issue suivie."

### 6.5 Rappels (same screens in Pro and Perso, filtered by space)

**List.** Toolbar `plus` = "Nouveau rappel". Sections: **Maintenant** (due), **À
venir**, **Expirés** (footer: "Les rappels expirés n'apparaissent nulle part
ailleurs."), **Terminés** (collapsed, 60 days). Inside a section, grouped by `group`,
else the tail of `where`, else "<machine> seulement", else "Général".

- Row: a round checkbox (44 pt hit area), title, context joining "ven. · 9 h 00",
  "chaque vendredi", "fait aujourd'hui", "jusqu'au 5 déc.", and for repeating ones
  "prochain : demain 9 h 00". Badges: `folder` + tail of `where`, `laptopcomputer` +
  machine (shown, never restricting).
- Tapping the checkbox: one-off "Marquer comme fait", repeating "Fait pour
  aujourd'hui". The row leaves with the undo toast "Rappel terminé · Annuler".
- "Reporter" offers "Demain", "Lundi prochain", "Choisir une date…" and rewrites `on`.
- Empty: "Aucun rappel." with the button "Nouveau rappel".

**Form (sheet, `Form`)**

| Field | Rule |
|---|---|
| Titre | Required, 200 max. Error "Il faut un titre." |
| Début | Date. Error "Il faut une date de début." |
| Heure | Toggle, then a time picker |
| Répétition | Jamais · Chaque jour · En semaine · Chaque <jour du début> · Chaque mois · Personnalisé… |
| Personnalisé… | Weekday multi-select chips (L M M J V S D), or "Tous les N jours" stepper. An unknown existing value is kept and shown as is |
| Heures | Repeating only: a list of times |
| Jusqu'au | Optional date, minimum = start. Error "La fin ne peut pas précéder le début." |
| Espace | Pro / Perso |
| Groupe | 80 max, with suggestions from existing groups |
| Détails | 4000 max. Placeholder "Vide : le titre suffit." |
| Dossier, Ordinateur | Read-only chips, caption "Se change sur un ordinateur." Preserved on save |

- A reminder without front matter opens read-only: "Ce rappel se modifie sur un
  ordinateur."
- Detail actions: "Marquer comme fait", or "Fait pour aujourd'hui" and "Arrêter ce
  rappel" (dialog "Arrêter ce rappel pour de bon ?"); "Reporter"; "Confier à Claude…";
  "Déplacer vers Pro / Perso"; "Supprimer le rappel" (undo toast "Rappel supprimé ·
  Annuler"). Terminés: "Restaurer", "Supprimer".
- Detail extras: "Prochaine fois : demain 9 h 00", "Dernière fois fait : aujourd'hui".

### 6.6 Handoffs

**List.** Toolbar `plus` = "Nouveau handoff". Sections: **À toi** (open plain notes
written on another computer; run notes that came back done, waiting for an answer or
failed), **Ouverts**, **Terminés** (collapsed, 60 days). Grouped by the tail of the
repo, else "Général". Newest first.

- Row context: "26 nov. · de mac · widgets · s'exécute seul sur windows · en cours".
  Status words: "en file" (`queued`, pending), "en cours" (pending, spinner), "terminé"
  (ok), "attend ta réponse" (attention), "échoué" (attention). A run note with
  `signed: false` adds "à signer sur un ordinateur" (attention): it will not run by itself.
- Empty: "Aucun handoff."

**Detail.** Chips: De, Écrit le, Dépôt, Branche, "S'exécute sur windows · portée push",
Statut "… sur <machine>". The body is rendered natively as markdown sections (Goal,
Where it stands, Decisions, Next steps, Open questions, "Run on <machine>" report,
replies), selectable, in its original language.

- **Editable** (no `run`): "Modifier" switches to a title field and a body editor
  (20 000 max, counter from 90%, monospaced toggle), "Enregistrer".
- **Self-running**: no Modifier. Note: "Ce handoff s'exécute seul sur un ordinateur :
  il se change là-bas."
- **Actions by case**

| Case | Actions |
|---|---|
| Open plain note | "Terminer", "Annuler le handoff", "Lancer sur un ordinateur…" (`play.circle`), "Copier la commande de reprise", and "Envoyer à l’assistant" (`paperplane`) when it names a GitHub repo and was not sent yet |
| Run note set for later, not started | "Lancer sur un ordinateur…" to change its computer, its time or stop it, "Annuler" |
| Run note that waits for an answer or failed | A reply composer pinned at the bottom ("Répondre…"), "Terminer". Sending adds the reply but does not queue the run again: the server cannot sign it (API §6.2). Footnote under the composer: "Ta réponse est ajoutée à la note. Pour relancer le run, signe-le sur un ordinateur (handoff.sh sign), puis réponds de là-bas." The note stays in À toi |
| Run note the hub signed, or note sent to the assistant, that waits for an answer or failed (`rescopable`) | As above, plus "Relancer avec d'autres réglages…" (`lock.open`) on the state card, in the ellipsis menu and the row's context menu. On a hub without a signing key, only a note sent to the assistant is `rescopable`: its job runs again with the new settings, under the same id |
| Plain note, or run note the hub signed (`copyable`) | Also "Copier pour un autre dépôt…" (`doc.on.doc`) in the ellipsis menu and the row's context menu |
| Run note done | "Lire le rapport" (scrolls to it), "Terminer" |
| Run note for another computer, not started | "Annuler" |
| Done or cancelled | "Restaurer", "Supprimer" |

- **Envoyer à l’assistant** starts a coding job on the note at once (API §6.2 "Sending to
  the assistant"), from the state card's capsule button, the ellipsis menu or the row's context
  menu (never a swipe). Toast "L’assistant lance le job 3f2a"; the state card then says "Envoyé à
  l’assistant · job 3f2a" and the action goes. A note that names no repo, jobs off or a note too
  long answer a toast that says why, without "Réessayer".
- **Relancer avec d'autres réglages…** is the go on a run that stopped because its scope,
  repo or branch did not allow the work: a reply never changes them. A sheet "Relancer le
  run" holds Dépôt (a picker of the user's GitHub repos, `GET /repos`, plus "Aucun dépôt"),
  Branche (empty: the default one) and "Ce que Claude peut faire" (the scopes' words of
  the New handoff sheet below), the note's own values first; its footer says the note is signed again and run once more, with the reply
  being typed, and that another repo or branch starts again under a new name from a fresh
  checkout, the old note closed. "Relancer" is enabled once something changed. Sent at once
  against the version shown (`POST /handoffs/{id}/scope`); toast "Relancé sur Mac"; a detail
  open on the old note shows the new one. A note the hub can no longer change shows why in
  the sheet. "Envoyer à l’assistant" is not offered on a Prod note: production work runs on a
  computer.
- **Copier pour un autre dépôt…** is for work that spans two repos, one note and one pull
  request each: the same sheet, titled "Copier pour un autre dépôt", without "Aucun dépôt",
  the first other repo picked. "Copier" writes the copy at once (`POST /handoffs/{id}/copy`,
  with an `Idempotency-Key` kept until it answers); toast "Copiée pour <repo>".
- **Supprimer le handoff** exists in every case. A plain note leaves with the undo
  toast "Handoff supprimé · Annuler". A self-running note that runs or is queued asks:
  "Ce handoff tourne (ou va tourner) sur windows. Le supprimer n'arrête pas un run déjà
  lancé." (Supprimer quand même / Annuler).

**Confier à Claude from a reminder with a folder.** The draft names the repos the folder
likely stands for (`repos`, API §6.2): with more than one, Dépôt is a picker of them, the
likeliest chosen; the second one is then a copy of the note.

**New handoff (sheet).** Titre (200) · Dépôt (`propriétaire/nom`, suggestions from known
repos, "Aucun" allowed; error "Le dépôt s'écrit propriétaire/nom.") · Branche (200) ·
Objectif (required, 6000) · Où ça en est (optional, 6000) · Prochaines étapes (required,
6000) · **Lancement**: Ordinateur (Aucun · Mac · PC); once one is chosen, "Lancer tout seul"
(Non · Maintenant · Plus tard, a date and time to come for Plus tard) and "Ce que Claude
peut faire": "Seulement regarder et faire un rapport" (`read`), "Modifier et committer,
sans pousser" (`edit`), "Committer, pousser et ouvrir une PR" (`push`), "Agir en
production" (`ops`: a secret, a deploy or a restart, with only the commands that computer
allows), the chosen one's line of *Confier à Claude* (§6.3) under the picker. Footnote: without a computer "Écrit depuis l'app, non signé : il ne
s'exécute jamais seul."; with one and Non, it waits there unsigned; with Maintenant or Plus
tard, Lineup signs it and that computer runs it by itself at its sync (API §6.2 "Signed by
the hub").

**Lancer sur un ordinateur (sheet).** From the ellipsis menu of the detail or the row's
context menu, on a `launchable` note: the same Lancement block without "Aucun", the current
choices filled in, "Enregistrer" once one changes (`POST /handoffs/{id}/launch`, against the
version shown). Toasts "Se lance sur Mac à sa prochaine synchro", "Se lancera sur Mac demain
8 h 00", "Handoff pour Mac, sans lancement".

### 6.7 Sessions

**List.** Grouped by day ("Aujourd'hui", "Hier", "lundi 23 novembre"). Search field
always visible.

- Row: title (custom title, else AI title, else first prompt), context
  "`lineup@hub-app` · `feat/hub/native-app` · mac", age. Third line (secondary, one
  line): the last prompt. Trailing PR capsules ("#135", tappable). A green dot when the
  session is open now on a computer.
- Filter chips: "Interactives" (default) / "Automatisations", Dépôt, Ordinateur (mac /
  windows), Période ("7 jours", "30 jours", "Tout").
- Footer: "Indexé depuis le 1er oct. · 412 sessions" and the per-computer upload
  freshness.
- Nothing uploaded: "Aucune session envoyée." with "Le hook d'envoi n'a encore rien
  transmis."

**Search.** Scope bar "Tout · Titres · Messages". Suggested tokens: `repo:widgets`,
`branche:feat/x`, `sur:mac`, `avant:2026-11-01`. Accents and case do not matter. Result
header: "12 résultats dans 5 sessions". Results are grouped by session: the session
row, then up to three snippets with the role ("Toi" / "Claude"), the time, and the hit
shown as a tinted semibold run (the server's « » markers are converted, never shown).
Tap opens the transcript at the message, highlighted once for 2 s. Empty query: recent
searches and the five latest sessions. No result: "Aucun message ne contient
« importer »." with "Chercher aussi dans les automatisations".

**Transcript.** Header: title, repo, branch (monospaced), computer, date range,
duration, PR capsules; version and entrypoint in the info popover. Reading column, 680
pt maximum on wide windows, text selectable everywhere.

| Element | Rendering |
|---|---|
| Prompt (`PromptBlock`) | Full-width block on `secondarySystemGroupedBackground`, 16 pt radius, label "Toi · 14:02". Slash commands as a monospaced capsule `/name args`. Pasted image: placeholder "Image jointe (non conservée)" |
| Reply | Plain body text, markdown rendered natively, code blocks in SF Mono on a tertiary fill with horizontal scroll and a copy button. No bubble |
| Tools (`ToolSummaryLine`) | One collapsed line per turn: `wrench.and.screwdriver` "14 outils · Bash 6 · Edit 4 · Read 4". Unfolds to name, short label and an ok / erreur mark. Once per transcript: "Les sorties d'outils ne sont pas conservées." |
| Other answers | Labelled inset rows: "Question", "Choix", "Plan", "Fichier envoyé", "Notification" |
| Sub-agent | Folded under the launching turn: "Agent : <description>" pushes its own transcript |
| Markers | Divider "Contexte compacté"; caption "Tour de 4 min 12"; away summary as an italic caption |
| Redaction | A gray capsule "secret masqué" |

- Navigation: "Sommaire" (the list of prompts) as a sheet on iPhone and the outline
  column on Mac (⌥⌘0); ⌘F find with next / previous; chevrons jump between prompts.
- Actions: "Copier la commande de reprise" (`claude --resume <id>`), "Créer un handoff
  depuis cette session", "Copier le message", share as text.
- Long transcripts load by pages around the anchor, with skeleton rows at both ends.

**Driving a session from the app.** Only while the hub serves `sessions_remote`
(hub-api.md §8.4): an older hub, or one that answers `404` on `/sessions/remote`, shows none
of what follows. Each computer is turned on in Réglages › Sessions (§9) and on the computer
itself (`session_remote.py on`).

- **Foot of the transcript** (main stream only, on the `bar` material, 680 pt column): the
  cards of what the session waits on, then the messages sent from the app, then the
  composer. Read again every 4 s while shown (there is no push for a prompt yet), and the
  transcript's tail with it while a message runs, so the reply appears by itself.
- **Composer**, when the session's computer is ready (open or closed: a closed session is
  resumed): a mode button (`slider.horizontal.3`; "Demander avant d'agir", "Accepter les
  modifications", "Plan d'abord", or a mode a later hub adds by its name), a growing field
  "Écrire à la session…", `arrow.up.circle.fill` (⌘↩). A computer offline still takes it:
  "L'ordinateur est hors ligne : le message attendra jusqu'à 48 h qu'il le demande." A
  computer turned on in the app but not ready shows its status line and "Réglages des
  sessions" instead of the field. A send reuses its idempotency key until it went through.
- **Messages sent**: the running and waiting ones, then the last one ended (for 15 min),
  each with its status glyph and state: "En attente de l'ordinateur", "En attente : la
  session est ouverte dans un terminal" (`held: open_in_terminal`), "En attente : un autre
  message tourne" (`busy`), "En cours", "Arrêt demandé", "Terminé", "Échec" (with the hub's
  detail), "Annulé", "Expiré : jamais envoyé"; "Annuler" on a waiting or running one.
- **Prompt cards** (`hubCard`, an amber hairline): `hand.raised` "Autorisation demandée" with
  the tool as a monospaced capsule, the summary and the detail (the command, the edit) in a
  monospaced, horizontally scrolling block; "Autoriser" (prominent) and "Refuser", which asks
  "Pourquoi ? (facultatif, dit à Claude)". A plan: "Plan à valider", "Approuver le plan" /
  "Refuser". A question: each question's header, text and choices as rows to tap (radio for
  one, checkboxes when "Plusieurs choix possibles"), "Autre réponse" for the user's own
  words, "Répondre" once every question has an answer. Under each: "Sans réponse à 14:32,
  c'est refusé." A card answered elsewhere, expired or canceled meanwhile leaves with its
  reason in words.
- **Badge**: the prompts waiting on every computer are the count of Sessions (the Mac
  sidebar, the Pro hub row), read once a minute and on each hub refresh.
- **Nouvelle session** (`plus` in the list's toolbar, ⇧⌘N; a sheet): Ordinateur (the ready
  ones), Dépôt (the folders the computer allows, its default chosen), Branche (facultatif,
  checked as the hub checks it: "Un nom de branche simple : lettres, chiffres et . _ / -"),
  Mode, Premier message; "Démarrer". The session is listed at once and its transcript opens,
  with the toast "La session démarre dès que l'ordinateur la demande." No computer ready:
  "Aucun ordinateur prêt…" with "Réglages des sessions".
- **Droits accordés** (the transcript's `ellipsis` menu, `checkmark.shield`; pushed): what
  the latest run from the app reported (`GET /sessions/{id}/rights`). Modes ("Mode du
  lancement", "Mode par défaut du projet"); rules in three sections, "Autorisé sans
  demander", "Demandé à chaque fois", "Refusé" (and "Autres règles" for a kind a later hub
  adds), each rule monospaced; "Hooks (s'exécutent d'eux-mêmes)": the event, the matcher
  ("tous les outils" without one) and the command; "Fichiers lus", each found or "absent".
  Every row carries its source as a capsule: "projet", "local", "runner Lineup". Footer:
  "Signalés il y a 5 min…", the truncation note, and that the user's own `~/.claude` is not
  listed. None reported yet: "Aucun lancement depuis l'app n'a encore signalé ses droits."
- **Refusals in words**, never a code: `403 untrusted_pairing`, `no_passkey`,
  `passkey_required`; `409 remote_off`, `no_runner`, `computer_off`, `no_repo`, `finished`,
  `answered`, `expired`, `canceled`.

## 7. Perso screens

### 7.1 Perso hub (iPhone tab root) and `PersoHero`

Large title "Perso" in SF Rounded over the `wash.perso` gradient.

**`PersoHero`** (22 pt radius card, one at a time, first match):

| Priority | Condition | Content |
|---|---|---|
| 1 | A saved run under 6 h old | "Reprendre · Séance A", "étape 14 sur 42", button "Reprendre" |
| 2 | A timer is ringing or running | Soonest timer with its ring, "Arrêter" or "Voir les minuteurs" |
| 3 | A cooking stepper has a saved step | "Reprendre pas à pas · étape 4 sur 9" |
| 4 | Inside a meal window with nothing logged for that moment | "Déjeuner ?" with "Photo du repas" and a `pencil` button |
| 5 | Otherwise | The next session of the most recent programme: "Séance B · ~42 min", button "Commencer" |

Then an inset grouped list:

| Row | Symbol (domain tint) | Summary |
|---|---|---|
| Sport | `figure.strengthtraining.traditional` | "3 programmes · dernière séance mardi", or "Programmes et historique des séances" when empty. Always shown |
| Journal alimentaire | `fork.knife` | Two mini gauges, "Aujourd'hui · 2 repas · 64 g prot", or "Rien de noté aujourd'hui", or "Repas et estimations de l’assistant" if the fetch failed. Trailing `camera.fill` button |
| Recettes | `frying.pan` | "3 recettes". Hidden when empty |
| Guides | `list.bullet.clipboard` | "2 guides". Hidden when empty |
| Rappels | `bell` | "1 maintenant" |
| Tâches de l’assistant | `sparkles` | "2 aujourd'hui" |
| Savoir | `point.3.connected.trianglepath.dotted` | "262 fiches · 11 groupes" (§7.12; opens with the space filter on Perso) |

Offline with a cache: footer "Hors ligne : les guides gardés s'ouvrent quand même."

### 7.2 Sport

**Sport home.** First row "Historique des séances" (`chart.line.uptrend.xyaxis`,
"Séances faites, ressentis, semaine par semaine"). Then a row per programme: title, the
session names joined with " · ", "Séance A · il y a 3 j". Toolbar `plus` = "Séance
faite". Empty: "Pas encore de programme : demande-en un à Assistant." Offline without cache:
"Hors ligne, et rien en mémoire pour l'instant."

**Programme.** Large title, description, chips "3 séances" and `dumbbell` + equipment.

- "Reprendre · <séance>" prominent button when a run under 6 h old exists.
- One card per session: name; chips `timer` "~42 min" (the ported `estimate`, 45 s per
  reps set) and "9 exercices"; session notes; then each circuit: name, "× 3 tours",
  "repos 20 s entre exercices · 1 min 30 entre tours", circuit notes, numbered
  `ExerciseRow`s (56 pt thumbnail, name, "12 répétitions" or "30 s", load capsule, first
  line of the cue). Tapping an exercise opens the exercise sheet.
- "Commencer la séance" per card. If a saved run exists: dialog "Une séance est en
  cours. La reprendre ou recommencer ?" (Reprendre / Recommencer). Recommencer drops
  the saved run.
- **Dernières séances**: buttons "Séance faite" and "Historique", then the last 10
  `LogCard`s. Tap opens the log form.
- Mac: sessions in two columns above 900 pt.

**Exercise sheet** (medium and large detents). Image (zoomable), name, amount, load,
rest, full instructions, "Dans cette séance : Circuit 1 · 3 tours", and "Dernières
fois" (the last three logged reps, load and effort pills for this exercise, read from
the cached history). Later: a "Progression" chart (§15).

### 7.3 Workout runner (full-screen cover, always dark)

The timeline is the ported `timeline(session)`, unchanged: one 10 s "prepare" step at
the start; a work step per exercise per round (0 s = reps exercise, no countdown); rest
= `exercise.rest ?? circuit.rest_between_exercises`; after the last exercise of a round
`rest_between_rounds` ("Fin du tour"); after the last round, if a circuit follows,
`rest_after || rest_between_rounds` ("Circuit suivant"); 0 s rests are skipped.

```
┌──────────────────────────────────┐
│ Fin      ▓▓▓▓▓▓░░░░░░░░   ≡  🔈  │  progress = index / steps
│ Circuit 1 · Tour 2/3 · 4/9       │  chips
│          ╭───────────╮           │
│          │  TRAVAIL  │           │  PhaseRing
│          │   0:24    │           │  SF Rounded light, tabular
│          ╰───────────╯           │
│  Squat gobelet                   │  title, bold
│  12 répétitions · 16 kg          │
│  Dos droit, genoux dehors        │  cue
│  [image]                         │
│  Ensuite · Pompes · 30 s         │
│  ┌ Ressenti · Squat · Tour 2/3 ┐ │  EffortBar (after a work step)
│  │ 1 2 3 4 5 6 7 8 9 10        │ │
│  └─────────────────────────────┘ │
│      ⏮       ( ⏸ )       ⏭      │  60 · 84 · 60 pt
└──────────────────────────────────┘
```

- **Top bar**: "Fin" (leading); `list.bullet` (session outline; tapping a step jumps to
  it) and the sound toggle `speaker.wave.2` / `speaker.slash` (trailing, remembered).
- **Chips**: circuit name, "Tour 2/3", "4/9".
- **`PhaseRing`**: diameter = min(74% of the width, 330 pt, 42% of the height); 9 pt
  stroke with the phase gradient and a soft glow; the stroke shows the elapsed
  fraction. Centre: the phase label ("Prêt ?", "Travail", "Repos", "Fin du tour",
  "Circuit suivant") and the clock `m:ss`.
  - Reps step: the leading integer of `reps`, with the unit below ("répétitions" by
    default, or the rest of the text such as "par jambe"), or "Go" when there is no
    number. The ring breathes. A small count-up chrono sits under it.
- **Exercise block**: name, amount ("12 répétitions · 30 s"), load capsule, cues, image
  (tap opens the exercise sheet). During a rest it shows the **upcoming** exercise
  under an "À suivre" chip.
- **Ensuite**: the exercise after, or "Dernier exercice · On termine fort".
- **Controls**: previous (60 pt), main (84 pt), next (60 pt). Main is `checkmark`
  ("Fait, exercice suivant") on a reps step, pause / play otherwise. Pause stores the
  remaining time; resume recomputes the end. Long-press on next: "Passer cet exercice"
  (not marked done) and, during a rest, "Ajouter 30 s de repos".
- **Background**: `runner.bg` with a radial wash of the phase colour at 12%, which
  cross-fades in 400 ms.
- **Landscape and Mac window**: ring on the left, exercise block and controls on the
  right.

**Cues**

| Moment | Sound | Haptic | Speech (fr-FR, rate 1.05) | Visual |
|---|---|---|---|---|
| Work starts | Bell, 1046 Hz | Two firm impacts | "<nom>. <quantité>" | Orange phase |
| Rest starts | Double tone, 587 Hz | One soft impact | "<Phase>. Ensuite, <nom>" | Mint phase |
| 3, 2, 1 s left | Short tone, 784 Hz | Light impact | none | Digits "beat" |
| 0 | none | none | none | Auto-advance |
| Session complete | Three bells | Success pattern | "Séance terminée, bravo !" | Ring closes |

- Audio session `.playback` with ducking: cues play over music, with the phone locked
  and with the silent switch on (setting "Sons même en mode silencieux", on). The sound
  toggle gates tones and speech, not haptics.
- The screen stays awake. In the background, phase changes are also scheduled as
  time-sensitive local notifications and the Live Activity keeps the clock (§11.2).
- **Persistence**: every step saves `{session, index, done, efforts, startedAt,
  updated}` on the device. Resumable for 6 h from "Reprendre" or by entering the same
  session.
- **Fin**: dialog "Terminer la séance et noter ce qui a été fait ?" (Terminer /
  Continuer). Next past the last step finishes as completed.

**Effort rating (`EffortBar`).** Replaces the PWA sheet that closed itself at an
unpredictable moment.

- When a work step ends, the step joins `done` and the bar slides up above the
  controls, never over the ring: "Ressenti · <exercice> · Tour 2/3" and a full-width
  **stepped track** of ten segments numbered 1 to 10, 56 pt tall, coloured green to red
  (`effort(n)`). A tap on a segment or a drag across the track sets the value; lifting
  the finger saves at once (haptic, toast "Ressenti noté"). On a 390 pt phone each
  segment is about 35 pt wide and 56 pt tall.
- It stays for the whole following rest and leaves when the next work step starts. With
  no rest after the step, it stays 8 s. A 2 pt line drains to show how long it stays.
- "Plus" (or a swipe up) opens the **effort sheet** (medium detent): the same track,
  the number and its word (1 "Très facile", 3 "Facile", 5 "Modéré", 7 "Dur", 9 "Très
  dur", 10 "À bloc"; the word of the highest threshold reached) in `effort(n)` colour,
  the legend "Facile / Modéré / Dur / À bloc", quick-note chips ("Ça tire", "Douleur",
  "Trop lourd", "Trop léger", "Technique à revoir"; multi-select, joined with commas),
  a free note (200 max), "Passer" and "Noter".
- A value is kept only if the track was touched or a note typed. A save stores
  `{round, rpe, note}` and replaces the same round. Anything not rated goes to the
  **À noter** queue of the Bilan. Nothing is lost silently.

### 7.4 Bilan (end of session, pushed inside the cover)

- Completed: title "Bravo !"; the ring closes and pulses once. Stopped early: kicker
  "Séance arrêtée", title "Bilan".
- Chips: total duration (`finishedAt − startedAt`), session name.
- **À noter** (if any round is unrated): compact rows "Squat gobelet · Tour 2" with ten
  44 pt pills; one tap rates.
- Per circuit: `Stepper` "Tours faits sur 3" (0 to planned, prefilled by `roundsDone`:
  a round counts when its last exercise is done).
- Per exercise: "Fait" toggle (on), "Reps" and "Charge" fields (prefilled from the
  plan: `reps` or "30 s"), effort pills per round ("T1 7"; dashed = unrated, tap to
  rate).
- "Ressenti global": `FeelingPicker`, five segments "Très dur | Dur | Correct | Bien |
  Facile" (values 1 to 5; tap again to clear). "Notes" (2000 max).
- "Enregistrer" (primary) and "Ne pas enregistrer" (dialog "Abandonner cette
  séance ?"). Both clear the saved run and return to the programme.
- Offline or failed send: the log goes to the outbox, toast "Hors ligne : gardée sur
  l'iPhone, envoyée dès que possible." A row "1 séance en attente d'envoi" shows in
  Historique until it is sent (retried at launch and when the network returns).

### 7.5 Historique des séances

- Segmented "Jour | Semaine" (default: the week of today). Chevrons step by 1 or 7
  days; forward is disabled once the range reaches today. A horizontal swipe on the
  week strip does the same.
- **`WeekStrip`**: L M M J V S D (Monday first) with day numbers, a dot when a session
  exists, today tinted, future days dimmed and inert. Tapping a day opens day mode.
- Chips: "3 séances", `timer` total duration.
- Week mode groups logs under day headings; day mode lists them. Empty: "Pas de séance
  ce jour-là." / "Pas de séance cette semaine." Offline: "Hors ligne : l'historique
  n'est pas joignable." (cached weeks still show, with their fetch time).
- **`LogCard`**: programme title; "mar. 24 · 18 h 30 · Séance A"; chips for the
  duration, the feeling label and the source ("Ajoutée après coup", "Notée par l’assistant");
  per circuit "2/3 tours" (secondary when short); per exercise the name with "12 ·
  16 kg" (struck through when not done); effort pills per round ("T1 7" in `effort(n)`;
  `pencil` when only a note; dashed outline when unrated); round notes ("Tour 2 : …");
  the log's notes. Tap opens the log form.
- **Semaines précédentes**: up to 12 rows "Semaine du 17 nov. · 3 séances", excluding
  the displayed week.
- Button "Ajouter une séance faite".

### 7.6 Log form (add or edit; sheet on iPhone, detail pane on Mac)

- **Add**: programme chips (only if more than one), then session chips (only if more
  than one), then the form prefilled by `plannedLog` (all rounds done, plan values).
  Offline without cache: "Hors ligne : les programmes ne sont pas joignables."
- **Kicker**: "Ajoutée après coup", "Notée par l’assistant" or "Séance chronométrée".
- **Fields**: Date (maximum today), Heure, Durée en minutes (1 to 600, stepper and
  field). Per circuit a **`RoundPicker`**: pills "Tour 1 … N"; tapping pill k sets k
  rounds done, tapping the last done pill sets k − 1. Per exercise: "Fait" toggle,
  "Reps", "Charge", one effort pill per round done (tap opens the effort sheet with
  "Effacer" and "Noter"). `FeelingPicker`. "Notes" (2000 max).
- **Save**: a new log is sent with source `later`; `completed` is true when every
  circuit reaches its planned rounds; efforts of rounds no longer done are dropped. The
  app sends the local date, time and time-zone identifier. It then shows the day in
  Historique with the toast "Séance mise à jour" or "Séance ajoutée".
- **Supprimer la séance** (edit only): the card leaves with the undo toast "Séance
  supprimée · Annuler".

### 7.7 Recettes and Guides (same components)

**List.** Row: title, "8 étapes · 45 min". Empty: "Rien ici pour l'instant : demande à
Assistant."

**Overview.** Kicker "Recette" or "Guide", large title, description, chips `fork.knife`
servings, `timer` duration, "8 étapes".

- Primary button (`domain.recipes`): "Commencer pas à pas", or "Reprendre pas à pas"
  when a step is saved.
- **`ChecklistCard`** titled "Ingrédients" (recipe) or "Matériel" (guide), grouped by
  `group`: round checkbox, name, quantity trailing; checked rows are struck through and
  dimmed. "Tout décocher" in the card header. The state is kept per guide on the
  device.
- **Étapes**: numbered steps with a bold title, the text, and a `TimerButton` "5 min ·
  <label>" when the step has a timer (label = `timer_label`, else the title, else
  "Étape N").
- Mac: checklist on the left, steps on the right.

**Cooking stepper** (full-screen cover, screen stays awake). "Étape 3 sur 8", segmented
progress, step title, step text in title2 (readable at arm's length), optional image,
timer button, "Précédent" / "Suivant" (60 pt high, half width each). A horizontal swipe
also changes step. An "Ingrédients" button opens the checklist as a sheet without
leaving the step. The last step reads "Terminé": it clears the saved step, releases the
screen, toasts "Bon appétit !" and returns to the overview. The step index is saved per
guide.

**Actions** (API §9.1, §9.2, §9.5). The overview's `ellipsis` menu, a row's context menu
(and its swipe on iPhone) and, on Mac, Édition › Supprimer through `menuBarActions`:

- **Ajouter comme repas** (recipes, sheet): "Portions mangées" (stepper by halves, 1 by
  default whatever the recipe makes, "La recette fait : 4 personnes" above it), "Quand"
  (date and time, now by default) and the five moment chips, which follow the time until
  one is picked. The meal is named after the recipe and keeps a copy of it, so the assistant
  estimates the share eaten from its ingredients. Toast "Ajouté au journal : <titre>" with
  "Voir", which opens the meal's day.
- **Modifier** (recipes and guides, sheet): title, "Portions" (free text), "Durée totale"
  (stepper by 5 min), description; "Ingrédients" lines with quantity (unit included,
  "200 g") beside the name and a group under them; "Étapes" with an optional title, the
  text and a "Minuteur" toggle (minutes, seconds, its name). Lines are added at the end,
  moved by drag ("Réordonner" on iPhone), "Monter" / "Descendre" in their context menu and
  as VoiceOver actions, removed by swipe or "Retirer". Empty lines are dropped on save; a
  missing title, no step, a step without text or an ingredient without a name are named
  under their field. A `412` keeps the draft, shows "Version enregistrée ailleurs" beside
  it and offers "Reprendre cette version". The draft lives in the store, so folding the
  phone keeps it.
- **Demander à l’assistant** (recipes, sheet; also in the list's toolbar and ⌘N on Mac):
  ingredient chips (from the recipe it was opened from, else none; "courgette, feta" adds
  two), "Nombre de recettes" 1 to 5, "Temps maximum", "Personnes", and the message they
  write: « Propose-moi 3 recettes avec : courgette, feta et citron. Enregistre-les dans
  mes recettes. ». Once edited, the message is the person's and the options no longer
  rewrite it ("Réécrire d'après les options"). "Envoyer" sends the text alone; the assistant
  answers in WhatsApp. The list then shows "L’assistant cherche des recettes…", then "2 nouvelles
  recettes de l’assistant" with "Voir", and reloads on the `guides` silent push.
- **Supprimer**: "Supprimer cette recette ?" / "Elle reste 30 jours dans la corbeille :
  l’assistant peut la remettre si tu le lui demandes." Then the recipe goes behind the undo
  toast "Recette supprimée · Annuler"; the delete is sent once the toast is gone. Its
  logs and the meals made of it still read.

### 7.8 Minuteurs

- Model: `{key "<guideId>:<stepIndex>", label, guide, total, end instant, paused
  remaining, done}`, saved on the device, surviving relaunch. A second start of a
  running key toasts "« Cuisson des pâtes » tourne déjà."
- **Minuteurs sheet** (from the Now bar; a sidebar entry on Mac; in the menu bar
  popover): each timer with a mini ring, label, guide title, countdown (tabular),
  pause / resume, cancel. "Nouveau minuteur" starts a free timer (duration wheel and an
  optional label; key `free:<uuid>`).
- **Expiry**: the row turns orange and wiggles; toast "Cuisson des pâtes : c'est
  l'heure !" (6 s); speech "Cuisson des pâtes, c'est l'heure"; the alarm (triple
  988 Hz tone and haptic) repeats every 2.5 s until dismissed with `checkmark`.
- **Locked or in the background**: each timer schedules an alarm at its end instant.
  With AlarmKit authorisation it rings through silent mode and Focus until stopped.
  Without it: a time-sensitive notification with the alarm sound and the actions
  "Arrêter" and "+1 min". Pausing or cancelling reschedules or removes it. A Live
  Activity shows the timers (§11.2).

### 7.9 Now bar

`tabViewBottomAccessory` on iPhone, visible on every tab while something is live.

| Live thing | Content | Tap |
|---|---|---|
| Workout run | Phase-coloured mini ring, phase, clock, exercise name | Returns to the runner |
| Cooking stepper | "Étape 4 sur 9 · <recette>" | Returns to the stepper |
| Timers | Mini ring, soonest label, countdown, "+2" | Opens Minuteurs |

When several are live, the bar shows the most urgent (ringing timer, then workout, then
soonest timer, then stepper) and a count. It uses the system accessory material.

### 7.10 Journal alimentaire

**Day screen.** Title "Aujourd'hui", "Hier" or a capitalised date ("Mardi 24
novembre"). Chevrons (forward disabled at today) and a horizontal swipe change the day.
A `calendar` button opens a popover calendar with a dot on days that have meals.

- **Totals card** (22 pt radius): two `BandGauge`s, "Protéines" (g) and "Énergie"
  (kcal). The track is scaled to `hi × 1.25`; the target band is drawn behind the fill;
  the fill shows the state with a word: `under` neutral "sous la cible", `in` green
  with `checkmark` "dans la cible", `over` yellow with `arrow.up` "au-dessus". Value in
  SF Rounded, band caption "100 à 125 g". Chips "L 62 g" and "G 210 g". Status line:
  "Estimé par l’assistant, 3 repas." or "L’assistant a estimé 2 repas sur 3."
- **Add row**: "Photo du repas" (primary, `camera.fill`; opens the camera, the library
  is one tap away) and a `pencil` button for a meal without photo.
- **`MealCard`**: photo (16:10; tap opens the full-screen viewer with pinch zoom and
  swipe down to close), moment chip with its symbol (Petit-déjeuner `cup.and.saucer`,
  Déjeuner `fork.knife`, Collation `carrot`, Apéro `wineglass`, Dîner `moon`), time,
  text, then the **`EstimateBlock`** on `assistant.fill`: `sparkles` "Estimation de l’assistant",
  protéines, kcal, optional L and G, the comment.
- **Estimate states**: "Estimation en cours…" with a small spinner (the meal is in the
  server's `estimating` list); the filled block; "Estimation indisponible · Réessayer".
  A photo still uploading shows a progress ring on the card; an offline meal shows "En
  attente d'envoi".
- **Card actions** (swipe and context menu): "Modifier" (the meal sheet, prefilled:
  time, moment, text, photo), "Corriger l'estimation…" (numeric fields protéines,
  kcal, lipides, glucides), "Supprimer" (undo toast "Repas supprimé · Annuler").
- Empty: "Une photo suffit : l’assistant s’occupe du reste."
- **Jours précédents** (30 days): a 7-day protein strip (one bar per day against the
  band), then rows "lun. 23 nov. · 4 repas · 112 g prot · 2 380 kcal" with a small
  in / under / over mark per gauge.
- Offline: the cached day shows with its age; adding works through the outbox.

**Meal sheet** (large detent). Title "Nouveau repas", or "Repas · <jour>" for another
day. Time picker (default now). Photo preview, or a dashed well "Ajouter une photo"
(camera or `PhotosPicker`). Five moment chips, preselected from the time: 05:00 to
10:30 breakfast, 10:30 to 14:30 lunch, 18:30 to 22:30 dinner, otherwise snack; Apéro is
one tap away. Text (1000 max, placeholder "Quelques mots (facultatif avec une photo)").
Footnote "Le dessert se note avec le déjeuner ou le dîner." "Annuler" / "Enregistrer".
Validation: "Une photo ou quelques mots, au moins." The photo is resized to 1600 px on
the long side, JPEG quality 0.82, before upload. The day is the phone's local date,
sent with the time zone.

**Fast capture.** The camera quick action (Home Screen, Control Center, Lock Screen
control, Action button) opens the camera, then the sheet prefilled.

### 7.11 Tâches de l’assistant

Sections **Aujourd'hui**, **À venir**, **Faites**. Row: title, time, repeat label, next
run; a "digest de 3" badge on a briefing and an indented "⤷ <digest>" line on a task
folded into one. Actions: "Passer aujourd'hui" (repeating), "Annuler la tâche" (undo
toast), "Déplacer vers Pro". Read-mostly: tasks are written by asking Assistant. Empty:
"Aucune tâche prévue."

### 7.12 Savoir (knowledge base: map, list and fiche)

Cross-space, like Aujourd'hui. The data comes from `docs/hub-api.md` §14; the build
items are A24 (app) and B15 (backend) in `apple/ARCHITECTURE.md`. Nothing here is built
yet. Figures (262 fiches, 378 links, 11 groups) come from the knowledge-base inventory
of 2026-11-26 and only size the examples.

#### 7.12.1 Name and vocabulary

| Thing | French UI word | Why |
|---|---|---|
| The section | **Savoir** | Short, not technical, covers both `knowledge/` and the memory folders. "Mémoire" was rejected: the app already uses "en mémoire" for its offline cache |
| The 3D view | **Carte** | |
| The 2D view | **Liste** | |
| A note | **Fiche** | Sam's own word |
| A cluster | **Groupe** | |
| Explicit link | **Lien** ("cite", "citée par") | |
| Similarity neighbour | **Proche** | kb's "reads like" |

SF Symbol for the section: `point.3.connected.trianglepath.dotted`.

#### 7.12.2 Job, mode, and what it must not become

**Job.** Two questions, in this order: "what do I already know about X?" (search, land
on the fiche, read it, walk to its neighbours) and "what does my knowledge look like?"
(see the groups, spot a lonely or a crowded area).

**Mode.** The app is Operate. The map is its fifth expressive place (after the Today
sentence, the ring, the gauges and the stepper), and the only one that is explorable.
The fiche stays plain Operate/Read: system type, `MarkdownText`, `ItemRow`s.

**Anti-goals.** A screensaver (no idle rotation, no particles, no glow, no bloom). A
hairball (similarity edges are off until a fiche is selected). A map that reshuffles
(positions come from the server and never depend on a filter, a device or a session).
A feature only the map can reach (everything is also in Liste).

#### 7.12.3 Where it lives

Savoir is **cross-space**, like Aujourd'hui: semantic neighbours ignore the Pro/Perso
border, and the Perso side alone is a handful of fiches.

| Platform | Entry | Layout |
|---|---|---|
| **iPhone** (and iPhone Duo folded, or unfolded in portrait) | A row "Savoir" in the Pro hub and in the Perso hub (same precedent as Rappels). Summary line: "262 fiches · 11 groupes". The row opens the same screen with the space filter preset to that hub. No fifth tab | Pushed screen. Map full-bleed under the bars; the fiche is a sheet over it |
| **Mac** | One sidebar item "Savoir" directly under "Aujourd'hui", above the PRO group. No count (nothing "needs you") | Sidebar, then Savoir over the rest of the window: **Liste** (320 pt), **Carte** filling the width, fiche in the trailing inspector (360 pt, widens to 640 pt, ⌥⌘I, existing toggle). A fiche opened by a link shows there, never in a second inspector |
| **Two panes** (iPhone Duo unfolded in landscape, and wherever `AdaptivePanes` splits, §19.3) | Same entries as iPhone | Carte leading, fiche trailing (the system places the split, on the hinge when the phone is half folded; else 55/45, fiche minimum 360 pt). No sheet. Folded, the filter and Carte / Liste buttons are in the side strip (§19.4) |
| Everywhere | `hub://note/<id>` deep link; a "Fiches" group in Recherche and in the ⌘K palette (local match on title, id, topics) | Opens Savoir with that fiche selected and the camera on it |

iPhone stack: `Pro | Perso › Savoir (Carte ⇄ Liste) › [sheet] Fiche › Fiche › …`

Fold and unfold keep the camera pose, the selection, the filters and the fiche's
scroll position: the sheet becomes the trailing pane and back (§19.5). With nothing
selected, the trailing pane shows the group list ("Groupes", §7.12.8), never an empty pane.

**Plein écran.** The map's bottom-trailing "Plein écran" button
(`arrow.up.left.and.arrow.down.right`) puts Carte over the whole display: a system
cover on iPhone and the Duo, folded or unfolded, so the trailing pane, the navigation
bar, the scope bar, the search field and the tab bar all go, and the split of the
arrangement is never touched. The cover comes up without the system's slide: the map
grows in from 97% and fades in 220 ms; under Reduce Motion it only fades. Zoom, orbit,
pan, the legend and Vue d'ensemble work as on the panes. Selecting a node shows its
fiche in the same sheet as on iPhone (peek, medium, large, trailing placement), over
the map and without leaving full screen: the sheet is the fiche's one way on a phone,
so full screen adds no second card to learn. The same button, now
`arrow.down.right.and.arrow.up.left` "Quitter le plein écran", leaves, as do the
VoiceOver escape gesture, Esc on a keyboard and the map's VoiceOver action. The
camera pose and the selection go back to the panes. Leaving the screen (another tab,
a pushed route, a sheet or a cover from the router), or switching to Liste, leaves
full screen, and nothing is kept across launches. Mac: "Agrandir la carte" in the
map's capsule hides the Liste column and the inspector; the inspector comes back
while a fiche is selected, and Esc (after deselecting and clearing the search) or
"Réduire la carte" brings the column back.

Mac wireframe:

```
┌ Sidebar ───────┬ Liste ───────────────────┬ Carte ─────────────────────┬ Fiche ────────────┐
│ Aujourd'hui  7 │ [Filtrer les fiches   ]  │                 · ·        │ ◆ Décision · Pro  │
│ Savoir         │ HOME-AGENT · SÉCURITÉ 41 │    lineup  ·●· ·       │ Acme deploys only │
│ PRO            │ ◆ Acme deploys only on…  │        ·  · ·──●           │ on Tuesdays       │
│ Pull requests  │ ● Rollback needs a…      │   ·  ·       ╲             │ acme-deploy-window│
│ …              │ ATELIER 37            │  ·  ●  atelier  ·       │ [acme] [release]  │
│ PERSO          │ ● …                      │      ·   ·                 │ Deploys go out…   │
│ …              │                          │ [Type ▾] [⤢] [+] [−]       │ LIENS (2) PROCHES │
│ Savoir · 14:32 │ 262 fiches               │ Savoir · il y a 4 min      │ …                 │
└────────────────┴──────────────────────────┴────────────────────────────┴───────────────────┘
```

iPhone wireframe (map, with the peek sheet up):

```
┌──────────────────────────────┐
│ ‹ Pro      Savoir     ⌯  ☰   │   ⌯ filters (badge = active count), ☰ Carte/Liste toggle
│  Tout | Pro | Perso          │
│        ·   ·                 │
│   atelier  · ●  ·         │
│      ·  ·──◉──·   lineup │   ◉ selected: tint ring, its edges lit, the rest dimmed
│         ·   ╲ ·              │
│   ·           ●              │
│                        [⌗]   │   ⌗ "Vue d'ensemble"
│                        [⤢]   │   ⤢ "Plein écran"
├──────────────────────────────┤
│ ◆ Décision · Pro        ‹ ›  │   peek detent (132 pt): type, space, title, 2 lines
│ Acme deploys only on Tuesdays│   drag up: medium, then large (full fiche)
│ 2 liens · 4 proches          │
└──────────────────────────────┘
  [ Rechercher dans Savoir   ]     system search field (bottom toolbar)
```

#### 7.12.4 Rendering technology

**Choice: RealityKit, through SwiftUI `RealityView` with a custom camera rig, and a
SwiftUI overlay for the labels.**

| Option | For | Against | Verdict |
|---|---|---|---|
| **RealityKit `RealityView`** | One SwiftUI view for iOS and macOS. Apple's current 3D framework. Entity hit-testing through SwiftUI gestures (`targetedToAnyEntity`). `AccessibilityComponent` per entity. `content.project(_:to:)` gives screen points for labels. Renders on Metal, with instancing | No line primitive and no distance fog on these platforms: both are hand-built (below). Text meshes are costly, so labels are not 3D | **Chosen** |
| SceneKit | Mature, has lines, fog and `SCNText` built in | Deprecated by Apple since the 26 releases: no new work should start on it, and it will not get the new platform features | Rejected |
| Metal (`MTKView`) | Total control, the lightest possible renderer for points and lines, trivially 120 fps | Two platform wrappers (`UIViewRepresentable` / `NSViewRepresentable`), shaders, camera, picking, colour management and accessibility all by hand. Most code to own for one person's app | Fallback only |

Why RealityKit is enough here: the realistic range is 262 nodes and about 1,100 edges
today, a few thousand within years. That is far inside what RealityKit draws at 120 Hz
on an iPhone when nodes share one mesh and a handful of materials.

How the scene is built:

- **Nodes**: one shared low-poly sphere mesh (icosphere, 80 triangles), unlit materials,
  one material per colour and state so draws batch. Per-node scale = size (§7.12.5). Each
  node entity carries a `CollisionComponent` (sphere, radius padded to the hit target)
  and an `InputTargetComponent`.
- **Edges**: two `LowLevelMesh` objects (explicit links, similarity), each one draw call,
  line topology, rebuilt only when the graph or the selection changes, never per frame.
  If hairlines prove too thin on the Mac, the fallback is camera-facing quads 1 pt wide
  from the same builder.
- **Fog**: computed on the CPU (262 distance tests per camera change): each node gets one
  of 6 opacity/desaturation tiers by distance from the camera's focus plane, so the far
  side fades into `map.bg`. Edges fade per vertex with the same ramp.
- **Halos**: one camera-facing soft disc per group, behind the nodes.
- **Labels**: SwiftUI `Text` in an overlay above the `RealityView`, positioned from the
  projected node points. This gives crisp text, Dynamic Type, system fonts, VoiceOver
  and selection for free. At most 40 labels on screen, placed greedily by priority with
  collision rejection, updated at 30 Hz at most while the camera moves.
- **Camera**: a `PerspectiveCamera` entity (vertical field of view 50°) driven by an
  orbit rig in `HubCore` (pivot, distance, yaw, pitch). The built-in
  `realityViewCameraControls` are not used: they cannot fly to a node or zoom toward
  the cursor.
- **Render on demand**: the scene only updates while the camera, the selection or a
  filter is changing. A still map costs no GPU time. Low Power Mode: 60 Hz cap, no
  inertia.

Performance budget, checked with a synthetic 2,000-node / 6,000-edge fixture: 60 fps
sustained on an iPhone 15-class device (120 on ProMotion), first frame under 300 ms
from a cached graph, memory under 60 MB for the scene.

Risk and exit: the two hand-built parts (lines, fog) get a half-day spike at the start
of item A24. All scene logic (rig maths, picking fallback, level of detail, label
choice, filters) lives in `HubCore` with no RealityKit import, behind a small
`GraphRenderer` boundary, so a Metal renderer could replace the RealityKit one without
touching the feature.

#### 7.12.5 Visual language

The map has both appearances and follows the system (unlike the runner, it is not
always dark). The fog colour is the background colour, so the far side dissolves.

| Element | Encodes | Rule |
|---|---|---|
| **Position** | Semantic distance | From the server (`docs/hub-api.md` §14). Close = reads alike. Never changed by the client |
| **Node size** | Hub score | World radius `r = 0.012 × (1 + 1.6 × weight)`, `weight` in 0…1 from the server (links in and out, plus half of the similarity edges, square-rooted). On screen: never under 4 pt radius, never over 22 pt |
| **Node colour** | Type (default) or space | Menu "Couleur" in the map's bottom-leading corner: "Type" / "Espace". It doubles as the legend (colour swatch, word, count) |
| **Node fill** | Validity | Filled = valid. Outline ring = expired (same idea as the "as last seen" glyph). Expired fiches are hidden unless "Afficher les fiches expirées" is on |
| **Group halo** | Cluster | A soft disc at the group centroid, radius = the group's radius, `label` colour at 5% (light) / 7% (dark). Neutral on purpose: colour already means type |
| **Link line** | Explicit link | Hairline, `map.edge` (label at 22%). Always drawn, fogged |
| **Proche line** | Similarity ≥ 0.55 | Hairline, `map.edgeSimilar` (label at 12%). Drawn only for the selected fiche (and for all when "Liens : Liens et proches" is chosen) |
| **Depth** | Distance from the focus plane | Opacity 100% → 28% and saturation 100% → 40% over the scene's depth. Floor 60% with Increase Contrast |
| **Selection** | Selected fiche | 2 pt `tint` ring around the node, its label always shown, its links and proches at 70%, its neighbours at full strength, every other node at 30% |
| **Filtered out** | Does not match the filters | Ghost: 10% opacity, no label, not tappable. Ghosts keep the shape of the map so filtering never disorients |
| **Search hits** | Match | Hits at full strength with labels; the rest ghosted; the camera frames the hits |

**Labels by distance (level of detail).** Three tiers, chosen from how much of the map
the camera sees (`distance / map radius`):

| Tier | Camera | Labels |
|---|---|---|
| Far (over 2.2) | Whole map | Group labels only ("lineup · sécurité", `.footnote` semibold, secondary, with the count "41" in monospaced digits), plus the selected fiche |
| Mid (0.7 to 2.2) | A few groups | The group label of what is in view, plus the 12 highest-weight fiches in the frustum |
| Near (under 0.7) | One neighbourhood | Every fiche within the focus depth, nearest to the screen centre first, 40 at most. Titles in `.caption`, one line, tail-truncated at 28 characters |

A label is the fiche title on a `.regularMaterial` capsule (so it stays readable over
nodes and lines), offset 6 pt to the right of its node. Labels fade in and out over
150 ms. Tapping a label is tapping its node.

**Type colours** (new tokens, §7.12.12). Nine kb types fold into six map categories so the
palette stays readable: `project`, `feedback`, `fact`, `reference`, `decision`, and
"Autres" (`howto`, `event`, `person`, `user`: 5 fiches today). On the map colour is a
reading aid, never the only carrier: the fiche, the list rows and every label on hover
or selection show the type's symbol and word.

| Type | French word | SF Symbol |
|---|---|---|
| `project` | Projet | `folder.fill` |
| `feedback` | Retour | `bubble.left.fill` |
| `fact` | Fait | `lightbulb.fill` |
| `reference` | Référence | `book.closed.fill` |
| `decision` | Décision | `checkmark.seal.fill` |
| `howto` | Mode d'emploi | `list.number` |
| `event` | Événement | `calendar` |
| `person` | Personne | `person.fill` |
| `user` | Profil | `person.crop.circle.fill` |

**Colour by space**: Pro = `tint`, Perso = `map.perso` (the orange of `wash.perso`).
With Differentiate Without Colour, Pro nodes are drawn as cubes and Perso as spheres,
echoing the square and circle of `SpaceMarker`.

#### 7.12.6 Gestures and controls

The camera is a turntable: it orbits a pivot, the horizon stays level, pitch is clamped
to ±85°. No roll. Distance is clamped between 0.08 (one fiche fills the view) and 4 map
radii. Orbit and pan have light inertia (off with Reduce Motion and Low Power Mode).

**iPhone / touch**

| Gesture | Action |
|---|---|
| One-finger drag | Orbit around the pivot. Starts only more than 24 pt from the leading edge, so edge-swipe back is never overridden |
| Pinch | Zoom toward the pinch centre |
| Two-finger drag | Pan (moves the pivot) |
| Tap a node or its label | Select: ring, peek sheet. The hit test takes the nearest node within 22 pt of the touch, so small nodes still have a 44 pt target |
| Tap the selected node again, or drag the sheet up | Open the full fiche |
| Double-tap a node | Fly to it: it becomes the pivot and the camera moves to the Near tier |
| Double-tap empty space | "Vue d'ensemble": frame everything that is not ghosted |
| Tap empty space | Deselect (the sheet drops) |
| Long-press a node | Context menu: "Ouvrir la fiche", "Centrer ici", "Voir ses proches", "Copier le nom", "Copier le lien" |

Two round buttons (44 pt, system glass) are stacked bottom-trailing above the sheet:
"Vue d'ensemble" (`viewfinder`) over "Plein écran" (`arrow.up.left.and.arrow.down.right`,
§7.12.3). The arrows were Vue d'ensemble's glyph until full screen took them, since
they read as "expand". Nothing else floats on the map on iPhone.

**Mac / trackpad and mouse**

| Input | Action |
|---|---|
| Drag | Orbit |
| Two-finger scroll | Pan |
| Pinch, or ⌘ + scroll, or a mouse wheel | Zoom toward the pointer |
| ⌥ + drag | Pan (mouse users) |
| Click a node | Select (list row and inspector follow) |
| Double-click a node, or smart zoom (two-finger double-tap) on it | Fly to it |
| Double-click empty space | Vue d'ensemble |
| Right-click a node | The same context menu as the long press |
| Hover a node | Shows its label and lights its links. A convenience only: selection gives the same and more |

Bottom-trailing on the map: zoom in, zoom out, "Vue d'ensemble", "Agrandir la carte"
(four 28 pt buttons).

**Keyboard** (added to the map of §3.4; single letters act only when the list or the map
has focus)

| Keys | Action |
|---|---|
| ↑ ↓ or J K | Move in Liste; the map follows the selection (camera flies when the fiche is off-screen) |
| ← → ↑ ↓ with focus on the map | Orbit by 15° steps. ⇧ + arrows pan |
| ⌘+ / ⌘− | Zoom in / out |
| ⌘0 | Vue d'ensemble |
| F | Fly to the selected fiche |
| ] / [ | Next / previous neighbour of the selected fiche (links first, then proches by score) |
| Return | Open the selected neighbour as the new fiche (walk the graph) |
| ⌘[ / ⌘] | Back / forward in the fiches visited |
| Space | Peek: unfold the list row (first lines of the fiche) |
| ⌘F | Focus "Filtrer les fiches". ⇧⌘F stays global search |
| ⌥⌘I | Show or hide the fiche inspector |
| ⌘C / ⌥⌘C | Copy link / copy `kb show <id>` |
| Esc | Deselect, then clear the search |
| ⌘1 / ⌘2 / ⌘3 | Scope Tout / Pro / Perso (the existing keys; the map's space filter follows the toolbar `ScopePicker` on Mac) |

Menus: "Présentation" gains "Carte", "Liste" (iPhone-width windows), "Vue d'ensemble",
"Zoom avant", "Zoom arrière", "Couleur ▸", "Liens ▸", "Afficher les fiches expirées".
"Aller" gains "Savoir" and "Fiche précédente / suivante".

**Motion.** Fly-to and Vue d'ensemble: 450 ms, ease-in-out, the pivot and the distance
interpolated together (one move, no bounce). Selection dim: 150 ms. First appearance:
the camera settles from 1.15× to 1.0× of the fit distance in 500 ms, once per launch.
Reduce Motion: every camera move is a 150 ms cross-fade to the end pose, no settle, no
inertia. Haptics (iPhone, "Haptique" setting): selection feedback when a node is
selected, light impact when a fly-to lands.

#### 7.12.7 The fiche (detail card)

One component, `NoteCard`, used in the iPhone sheet (peek 132 pt / medium / large), the
Duo trailing pane, the Mac inspector and, on Mac, its own window on double-click in
Liste (reading a long fiche beside the terminal).

Order, top to bottom:

1. **Header.** Type symbol and word in the type colour's text variant, then
   `SpaceMarker` and "Pro" / "Perso". Trailing: back and forward chevrons (the fiches
   visited in this visit), and a `⋯` menu.
2. **Title** in `.title2` semibold (two lines, then it wraps fully in the large
   detent). Under it the id in SF Mono, secondary: `acme-deploy-window`.
3. **Facts line**, `.footnote` secondary, wrapping chips:
   - folder chip (`folder` + "lineup"), tap = filter the map on that folder;
   - topic chips (tap = filter on that topic);
   - "Créée le 2 mars 2026";
   - validity, only when set: "Valable jusqu'au 1 janv. 2027", or in
     `status.pendingText` with `exclamationmark.triangle`: "Expirée depuis le 1 janv. 2027";
   - origin: "Écrite par toi" (`trust: user`), "Écrite par un agent" (`agent`),
     "Source externe" (`third-party`), followed by the source when known
     ("session", "PR acme/widgets#12", "curation").
4. **Body**: `MarkdownText`, text selection on. `[[name]]` and `[[name|alias]]` become
   in-app links in `tint` that open that fiche. A link to a fiche that does not exist
   is secondary text with a dotted underline and the label "Fiche manquante". For a
   `third-party` fiche, web links are disabled and a `SourceBanner` says "Contenu
   externe : les liens sont désactivés." (same rule as PR and transcript text).
5. **Liens (n)**: `ItemRow` compact, one per neighbour, context line "cite" or "citée
   par" (or both: "liens dans les deux sens").
6. **Proches (n)**: the five nearest by similarity, context line "Très proche" (0.75
   and over), "Proche" (0.65 to 0.75) or "Voisine" (0.55 to 0.65), with the score in
   caption monospaced digits ("0,72").
7. **Même sujet** (collapsed): other fiches sharing a topic, by topic.

Tapping any neighbour swaps the card to that fiche (cross-fade 150 ms, scroll reset),
moves the selection and flies the camera. The visited trail feeds the back and forward
chevrons. The peek detent shows items 1 and 2 and the line "2 liens · 4 proches".
While the sheet is at peek or medium, the map behind stays interactive.

`⋯` menu: "Centrer sur la carte", "Voir ses proches" (selects it and frames it with its
neighbours), "Copier le nom", "Copier le lien", "Copier la commande" (`kb show <id>`),
"Ouvrir dans une fenêtre" (Mac). V1 is read-only: no edit, no delete, no move.

#### 7.12.8 Liste (the 2D view, and the accessible equal)

A plain `List`, sections = groups (header: group label and count), rows = `ItemRow`:
type glyph, title, context line "dossier · 3 liens", trailing the creation age and the
space marker. Sort menu: "Par groupe" (default), "Par dossier", "Par type", "Les plus
liées", "Les plus récentes". The same filters and search as the map; selection is
shared, so switching view keeps the place.

On Mac it is always there (the list column). On iPhone it is one tap away (`list.bullet`
/ map symbol toggle in the navigation bar). In the two-pane layout the toggle swaps
the leading pane.

"Groupes" (the trailing pane's resting state with two panes, and the first section of
the filter sheet, the Mac inspector with nothing selected) opens on a segmented "Par sujet
/ Par source", remembered per device (default "Par sujet"):

- **Par sujet**: one row per group, "lineup · sécurité", count, the three top topics;
  tapping flies to the group.
- **Par source**: one section per source, named as in the Dossier filter: the assistant's name and
  "Connaissances" first, then the others by size ("Mémoire globale", "Dépôts ›
  lineup", "Dossiers › Atelier"). The source row (root symbol, name, count)
  keeps only that source on the map (the Dossier filter) and frames it; tapping it again
  lifts the filter. Under it, the groups holding its fiches with the count of its own
  fiches, largest first, "Sans groupe" last; tapping one keeps the source and frames the
  group's fiches in it. Past four groups a source shows three and "Tout voir (9)".
  Counts follow the space and the other filters, never the Dossier filter, so choosing
  a source leaves the others listed. VoiceOver: "Dépôts, lineup, 41 fiches,
  3 groupes".

#### 7.12.9 Search

The system search field ("Rechercher dans Savoir"; "Filtrer les fiches" on Mac).

- **While typing**: instant local match on title, id, topics and folder (accents and
  case ignored). Hits light up, the rest ghosts, the count shows under the field
  ("12 fiches"). The camera does not move while typing.
- **250 ms after the last key**: the server search (full text, then semantic) adds its
  hits under "Dans le texte", each with a snippet where the match is highlighted.
  Only that section shows skeleton rows while it loads. Offline: the section says
  "Recherche dans le texte indisponible hors ligne."
- **Results** show as a list: under the field on iPhone (a medium sheet over the map),
  in the list column on Mac. Return, or tapping a result, flies to it and opens its
  peek. "Voir sur la carte" (iPhone) dismisses the list and frames all hits.
- **No result**: "Rien pour « xyz »." plus "Chercher aussi dans les fiches expirées"
  when that filter is off.
- Recherche (the global tab) and ⌘K list a "Fiches" group from the cached graph;
  opening one lands in Savoir on that fiche.

#### 7.12.10 Filters

iPhone: a sheet from the filter button (badge = number of active filters). Mac: a
popover from the same button in the toolbar. Changes apply live.

| Filter | Control | Notes |
|---|---|---|
| **Espace** | Segmented "Tout / Pro / Perso" | iPhone: also shown under the navigation bar. Mac: it is the toolbar `ScopePicker` |
| **Type** | Multi-select chips with counts ("Projet 109") | The legend when colour = Type |
| **Dossier** | Multi-select list, two levels (root, then project): "Connaissances", "Mémoire globale", "Dépôts › lineup", "Dossiers › Atelier" | |
| **Sujets** | The 20 most used topics as chips | |
| **Liens affichés** | "Liens" / "Liens et proches" | |
| **Couleur** | "Type" / "Espace" | |
| **Afficher les fiches expirées** | Toggle, off | |

Footer: "Réinitialiser" (disabled when nothing is set). Filters and the colour mode are
remembered per device; the search is not. A filter that matches nothing shows, over the
ghost map, "Aucune fiche ne correspond." with "Réinitialiser les filtres".

#### 7.12.11 States

| Situation | Treatment | Copy |
|---|---|---|
| First load, no cache | Liste shows `SkeletonRow`s. The map area is `map.bg` with one caption, no spinner, no fake nodes | "Préparation de la carte…" |
| Cached graph | Shown at once; the refresh is silent. If the graph changed, nodes move to their new places over 600 ms (cut with Reduce Motion) and a toast says "Carte mise à jour · 3 nouvelles fiches" | |
| Offline, graph cached | Banner. The map, Liste, filters and local search work fully | "Hors ligne · données de 14:32" |
| Offline, fiche never opened | The header and facts render from the graph; the body area says | "Cette fiche n'a pas encore été ouverte sur cet appareil." + Réessayer |
| Offline, no cache | `EmptyState` | "Hors ligne, et rien en mémoire pour l'instant." + Réessayer |
| Feature off on the server (404 `not_found` on the graph) | `EmptyState`; the hub rows and the sidebar item stay | "La base de connaissances n'est pas activée sur le serveur." |
| kb unreachable, server has its last copy | Amber `FreshnessChip` | "Savoir · il y a 3 h" |
| kb unreachable, nothing stored (502) | Quiet failure row | "Savoir indisponible · Réessayer" |
| Layout not ready (index building) | Liste works; the map shows the caption | "La carte se calcule. Les fiches sont déjà dans la liste." |
| No fiche at all | `EmptyState` | "Aucune fiche pour l'instant." |
| Fiche gone (404) | Toast, refresh, deselect | "Introuvable : cette fiche a été renommée ou supprimée." |
| Fiche body loading | Three redacted lines under the real header | |

Freshness: a `FreshnessChip` "Savoir · il y a 4 min" in the list footer (Mac) and at
the foot of the filter sheet (iPhone). Plain under 30 min, amber from 30 min to 2 h,
banner over 2 h: "Savoir n'a pas été actualisé depuis 2 h." Pull to refresh in Liste
and ⌘R ask for a refresh.

**Privacy.** Every fiche in the Pro space sits behind the "Verrouiller l'espace Pro"
lock like any Pro screen: while locked, Pro nodes are drawn but unlabelled and not
openable. Savoir has no widget and sends no notification. Fiche bodies are cached only
once opened, with the same file protection as transcripts, and "Vider le cache" and
unpairing erase them.

#### 7.12.12 Tokens and components added to §12

Starting values, to be checked on device in both appearances and with Increase
Contrast, like every token of §12. Node colours must reach 3:1 against `map.bg`.

| Token | Light | Dark | High contrast (light / dark) | Use |
|---|---|---|---|---|
| `map.bg` | `#F4F4F6` | `#0B0C10` | `#FFFFFF` / `#000000` | Map background and fog colour |
| `map.edge` | `label` at 22% | `label` at 26% | `label` at 50% | Explicit links |
| `map.edgeSimilar` | `label` at 12% | `label` at 14% | `label` at 32% | Proches |
| `map.halo` | `label` at 5% | `label` at 7% | 1 pt ring, `label` at 30%, no fill | Group halo (also the Reduce Transparency form) |
| `map.perso` | `#E8590C` | `#FF7A1A` | `#B54708` / `#FF9A4D` | Perso nodes in colour-by-space |
| `kb.project` | `#2F6FDE` | `#5B9BFF` | `#0F4FB8` / `#8FBAFF` | Projet |
| `kb.feedback` | `#D9730D` | `#FF9F45` | `#A04E00` / `#FFB974` | Retour |
| `kb.fact` | `#0E8F86` | `#3DD6C8` | `#066660` / `#7BE6DC` | Fait |
| `kb.reference` | `#B8418F` | `#F07CC3` | `#8A2468` / `#F7A6D8` | Référence |
| `kb.decision` | `#8A7A00` | `#E6C84A` | `#655900` / `#F0DA7E` | Décision |
| `kb.other` | `#6E6E73` | `#98989D` | `#48484A` / `#C7C7CC` | Autres |

Text in a type colour (the header word) uses the high-contrast value in light mode so
it reaches 4.5:1. The tint stays the only colour on controls and on the selection ring.

Components (`HubDesign`): `NoteCard`, `NoteRow` (an `ItemRow` configuration),
`TypeGlyph`, `MapLegend`, `MapLabel`, `MapControls`. The scene itself (`GraphMapView`)
lives in the feature folder, because it imports RealityKit.

Sizes: node hit target 44 pt; map buttons 44 pt (iPhone) / 28 pt (Mac); peek detent
132 pt; inspector 360 pt; label capsule padding 4 × 8, radius capsule; selection ring
2 pt.

#### 7.12.13 Accessibility

- **Liste is the equal of the map**, not a degraded mode. With VoiceOver or Switch
  Control running, Savoir opens on Liste (iPhone) and focus starts in the list column
  (Mac). The choice can be changed and is remembered.
- **VoiceOver on the map.** The map is one adjustable element: "Carte, 262 fiches,
  11 groupes. Fiche sélectionnée : Acme deploys only on Tuesdays." Swiping up and down
  walks the selected fiche's neighbours, or the groups when nothing is selected, and
  announces each ("lineup, sécurité, 41 fiches"). Custom actions: "Ouvrir la
  fiche", "Vue d'ensemble", "Zoom avant", "Zoom arrière", "Passer à la liste", "Plein
  écran" (or "Quitter le plein écran"; the escape gesture also leaves it).
- **Rows**: "Acme deploys only on Tuesdays, décision, Pro, 2 liens, 4 proches, créée le
  2 mars 2026." Expired is spoken: "expirée". In the fiche, each neighbour row says how
  it relates: "citée par", "très proche".
- **Colour independence**: type and space always have a symbol and a word in rows,
  labels on selection, and the fiche. Differentiate Without Colour: cubes for Pro in
  colour-by-space; expired stays an outline.
- **Dynamic Type**: map labels follow `.caption` up to the first accessibility size,
  then stop growing while the number of labels halves; the fiche and Liste scale fully
  to AX5 (chips wrap, rows stack).
- **Reduce Motion**: cross-fades for every camera move, no inertia, no settle.
  **Reduce Transparency**: halos become rings, label capsules become solid.
  **Increase Contrast**: fog floor 60%, stronger edges, 1 pt outline on nodes.
- **Keyboard and Full Keyboard Access**: everything in §7.12.6; nothing needs a pointer,
  a hover or a long press. **Voice Control**: map buttons are labelled ("Vue
  d'ensemble", "Zoom avant", "Zoom arrière", "Filtres", "Liste").
- **Language**: fiche titles and bodies keep their language; a run known to be English
  is tagged so VoiceOver switches voice.

#### 7.12.14 V1 and V2

**V1**

- Entries (two hub rows, Mac sidebar item, `hub://note/<id>`, "Fiches" in Recherche and ⌘K).
- Carte: server positions, size by hub score, colour by type or space, fog, group
  halos and labels, explicit links, proches for the selection, three label tiers.
- All gestures, Mac controls and keys of §7.12.6; fly-to; Vue d'ensemble.
- Fiche: header, facts, markdown body with wikilinks, Liens, Proches, Même sujet,
  back and forward, copy actions.
- Liste with sorts; local search plus server search; the filters of §7.12.10.
- States of §7.12.11, offline with the cached graph and opened fiches, Pro lock.
- Accessibility of §7.12.13. Layouts: iPhone, iPhone Duo folded and
  unfolded (§19), Mac.

**V2** (designed for, not built first)

- "Déplacer vers Pro / Perso" (writes `space:` into the note) and editing a fiche in
  `knowledge/`.
- Full offline: every fiche body bundled.
- "Santé": the lint findings (near-duplicates, orphans, stale decisions, dangling
  links) as a map overlay and a list.
- Colour by folder or by group; a time scrubber ("la carte au 1er septembre"); new
  fiches of the week highlighted.
- Path between two fiches; "ask the assistant about this group".
- Links from a fiche to its source session or PR inside the app.
- A silent push when the graph changes; Spotlight indexing of fiche titles.
- Level of detail beyond 5,000 fiches (group-level impostors), visionOS volume.

#### 7.12.15 Decisions left to Sam

1. **Name**: "Savoir" (proposed) or another word.
2. **iPhone entry**: rows in the two hubs (proposed) or a fifth tab.
3. **Azure DevOps-related fiches** (3 under `dev.azure.com/acme-org`, plus a few in
   `knowledge/`): shown like the others behind the Pro lock (proposed), or left out of
   the phone.
4. **The Pro/Perso pass** over the 70 fiches of `knowledge/` and `memory/`: let the
   topic rule decide (proposed for V1), or write `space:` into them once by hand.

### 7.13 Discussion (the in-app chat)

The conversation with the assistant, the same one WhatsApp or Telegram carries, over
`docs/hub-api.md` §20. Shown only while the hub serves `chat` (`GET /about` features, or a
`404` on `GET /chat`); demo mode shows a sample thread with a card to answer.

**Where.** iPhone: the root of the Assistant tab (above). Mac and iPad: "Discussion" in the
sidebar, after Aujourd'hui; the list column lists the threads ("Dans l'app" first, then each
other chat with actions waiting), the detail column is the conversation. A banner at the top
of the thread ("1 action attend dans WhatsApp") opens those actions in a sheet, answered as
a tick in that chat's poll would.

**The thread.** Readable width, newest at the bottom, a time separator after a gap. The
user's words: a tinted bubble on the trailing side. The assistant's: markdown across the
column, no bubble. What it says by itself (a briefing, a task's report): a tinted block with
"Sans que tu demandes". Progress ("Je lis tes mails…") shows while the turn runs, folds once
the reply is there; "Arrêter" stops the turn. A result line (done in green, failed in red,
declined quiet) follows each answered card. Pictures as thumbnails opening full size, other
files as chips. Replies arrive whole (server-sent events, polling every 2 s while a turn
runs when the stream is not available); a message that cannot leave stays with "Réessayer".

**The card of actions (a native poll).** One line per action, its whole sentence, a
checkbox while it waits. "Tout cocher", then "Accepter la sélection (n)" / "Tout accepter"
(both confirm in a dialog) and "Refuser". Each line then shows its state with a symbol and
a word: En cours, Faite, Échouée, Refusée (struck through), Expirée. What the request read
sets the warning: others' words, a quiet note; words aimed at an assistant ("hostile"), a
red border, "Contenu suspect" and a warning haptic on confirm. Words typed in the chat never
approve anything: only these buttons do. A changed card (`409 proposal_changed`) reloads
and says so. A question with options (`choice`): one tap answers, or tick then "Envoyer".

**An email to send (`mail_send`).** An action that sends one of the user's drafts shows the
email exactly as it will go, in an inset block: "Mail à envoyer · <mailbox>", De, then À, Cc
and Cci when there are any with every address on its own line (never folded nor cut), "4
destinataires", the subject in semibold, the whole text with its line breaks (folded after
six lines behind "Tout afficher"), and one row per file (name, then type and size). Every word of it is
plain text. It has its own "Envoyer" (prominent) and "Ne pas envoyer", acting on that email
alone: it never gets a checkbox, "Tout accepter" and a selection skip it, and a card that
also holds other actions says "Un mail part seulement avec son propre bouton Envoyer." above
their buttons. After the tap, no dialog: "Envoi dans 8 s" counts down beside "Annuler
l'envoi" (red, prominent) while the hub holds it; then "Envoi…", then "Envoyé", "Pas envoyé"
with the hub's reason, or "Annulé : rien n'a été envoyé." A cancel too late says "Trop tard :
le mail est déjà parti." An email this build cannot draw whole (a field missing, a file it
cannot read, no digest) shows its sentence, "Ce mail ne peut pas être affiché en entier ici,
donc il ne peut pas être envoyé d'ici. Envoie-le depuis ton app de mail, ou depuis l'app web."
and "Ne pas envoyer" alone: never an "Envoyer". The go on an email names its card's digest;
a hub's `409 card_unseen` says "Ce mail n'est pas parti, car il n'a pas pu être affiché en
entier ici."

**Voice.** Shown when `voice.transcription` is on. Hold the microphone to talk, release to
send; slide up to the lock to keep talking hands-free, then send or bin; slide left to
cancel; a tap starts a hands-free note (on the Mac, a click). Pulsing dot, timer, live
waveform; the note stops itself at `voice.max_seconds`. The transcript appears under the
bubble ("Transcription en cours…" until it does). Voice replies play with a waveform drawn
from the audio, scrubbing by dragging or with VoiceOver's adjust gesture. The first press
asks for the microphone; refused, an alert leads to the system settings. The keyboard's own
dictation works in the text field.

**Composer.** "+" (Photos, Appareil photo on iPhone, Fichier: up to 4, 10 Mo each, 15 Mo in
all), a field growing to six lines, then send (or the microphone while empty). Return sends
on a hardware keyboard, Shift-Return makes a new line, ⌘↩ sends. Files pasted (the Paste menu
on iPhone, ⌘V on the Mac and the web) or dropped on the chat (Mac, web) join the message as
the ones from "+"; copied text, even with a picture of itself, pastes as text in the apps.

**Links.** Links in replies stay live. A clean one opens at once, a `hub://` one opens its
screen; a link that may be phishing first shows a small warning: "Ce lien mène à" and the
real site, large, then why, "Vérifie avant de l'ouvrir.", "Annuler" (default) and "Ouvrir
quand même" (a native alert on iPhone and Mac, an alert dialog on the web; warning haptic).
It asks when any of these holds: the message's request read others' content (`read` of
hub-api §20.2) and the site is not one the user sent (in a message or a voice note) or
opened in this thread; the link's text shows another site than its target; the host is
punycode, holds non-ASCII or encoded characters (homograph); the host is an IP address;
the URL carries a name before `@`; the host is a known shortener; the scheme is not
`http(s)`, `hub`, `mailto` or `tel`; an in-app link with parameters (it does something:
`hub://meals?new=photo`) in a message that read others' content. `javascript:`, `data:`,
`file:`, `vbscript:`, `blob:` and `hub://pair` never open: pairing only starts from a QR
code or the system. A result written after a tap carries the strictest `read` of the
actions that ran, and a line the hub sends outside a request reads `others`. The rules live in `HubCore/LinkCheck.swift` and the web's
`features/chat/linkCheck.ts`, tested on the same cases
(`web/lineup/src/features/chat/linkCheck.cases.json`).

**Notifications** (§11.1): `chat.reply` and `chat.proposal`, only while no app has the
stream open. "Répondre" answers in the chat from the notification; a card of actions only
opens the chat, since each line must be read before it runs.

## 8. Recherche

One field, `ScopePicker` chips under it.

- Empty: recent searches, "Suggestions" (the top inbox rows), quick filters "PR",
  "Sessions", "Rappels", "Recettes".
- Results grouped by type, in this order: Actions, Rappels, Handoffs, Pull requests,
  Issues, Programmes, Recettes, Guides, Repas (text), Sessions (full text, top 5 then
  "Voir les 37 résultats"). Local types answer at once from the cache. Sessions come
  from the server (debounced 250 ms) and only their section shows skeleton rows.
- A "Fiches" group (Savoir, §7.12.9) sits after Guides: a local match on title, id and
  topics from the cached graph. Opening one lands in Savoir on that fiche.
- No result: "Rien pour « xyz »." plus "Chercher aussi dans les automatisations" when
  that filter is off.

## 9. Onboarding, pairing, settings

### 9.1 First run (full-screen cover, three steps)

1. **Bienvenue.** "Tout ce qui t'attend, au même endroit." Button "Appairer cet
   appareil".
2. **Appairage.**
   - iPhone: "Scanner le code" (camera, "Scanne le code affiché sur ton Mac") or
     "Coller le code". A `hub://pair` link opened on the device pairs directly (the assistant can
     send one).
   - First Mac: a paste field, help text "Demande un code d'appairage à l’assistant, ou crée-le
     avec la commande d'administration."
   - Once a device is paired: Réglages › Appareils › "Appairer un appareil" shows a QR
     code and a link, valid 10 minutes.
   - The token goes to the Keychain (this device only, never synced).
   - Errors: "Ce code a expiré ou a déjà servi. Demande-en un nouveau.", "Serveur
     injoignable. Vérifie la connexion."
3. **Autorisations**, each with one reason line, all skippable: Notifications ("Pour
   les PR, les rappels et les minuteurs."), Alarmes ("Pour que les minuteurs sonnent
   même en silencieux."). The camera is asked at the first photo. Then "Par quoi
   commencer ?" (Tout / Pro / Perso).

The first sync shows skeletons behind the caption "Préparation…", never a blocking
spinner.

### 9.2 Unpaired

A 401 anywhere shows a full-width banner "Cet appareil n'est plus appairé." with
"Appairer à nouveau". Cached content stays readable. Writes are refused with the same
sentence.

### 9.3 Réglages (inset grouped; tabs on Mac)

| Section | Content |
|---|---|
| **Espaces** | "Au lancement" (Tout / Pro / Perso / Le dernier utilisé). "Groupes Pro" (editable list). "Un mode de concentration peut choisir l'espace" with a link to the Focus settings |
| **Comptes** (while the hub serves `accounts`, hub-api.md §28) | One row per account: the provider's tile, its name, the address, what it is used for ("Mails · Agendas", "En pause") and a warning line when it must sign in again. A row opens the account: "Compte utilisé" (the account's pause), then one section per service it offers: on, "Lecture seule" or read and write, "En pause"; for mail "Nouveaux mails dès leur arrivée" (and "Envoyer après ton accord" once the hub can send); for calendars each one's switch (in the agenda), "Relire la liste des agendas", and with write access "Nouveaux événements" (where events may go, "Agenda par défaut"); "Anniversaires des contacts". "Retirer le compte" asks first. "Ajouter un compte" opens a sheet: the providers this hub signs in to, then "À utiliser" (the services, read or write) and the sign-in: a password form (address, app password in a `SecureField` emptied once sent, a link to make one, the servers for "Autre hébergeur"), "Se connecter avec Google" (`ASWebAuthenticationSession`, PKCE; the code goes to the hub), or "Se connecter avec Microsoft" (the code in large monospaced type, "Copier", "Ouvrir la page", the hub followed every few seconds). Every switch applies at once; a refusal puts it back with the hub's reason in words |
| **Notifications** | One toggle per type (§11.1). "Masquer les titres Azure DevOps" (on). Badge: "À traiter" in Pro / Les deux / Aucun |
| **Séance** | Sons, Voix (voice and rate), Haptique, "Sons même en mode silencieux", "Garder l'écran allumé", "Préparation : 10 s" (read-only), Live Activity |
| **Santé** (iPhone and iPad only; while the hub serves `apple_health`, hub-api.md §32; not in the demo) | "Ce que Lineup peut lire": one switch per type the hub takes (Pas, Séances de sport, Sommeil, Fréquence cardiaque, au repos, Variabilité, Poids, Énergie active); a footer says it goes to the hub alone, never iCloud, and that unticking deletes it from the hub. Ticking one asks iOS for read access to that type (`HKHealthStore.requestAuthorization`, read only, never write), then reads and sends it in the background (observer query, background delivery, anchored queries; an anchor moves only once the hub took the samples). The first time the app sees a hub that serves `apple_health` (turned on from Fonctionnalités, or a hub that already had it; remembered per hub, never in the demo, never over onboarding), Réglages › Santé opens by itself with an explanatory line on top. "Tout autoriser" asks iOS once for every type (its own sheet lets the person pick each) and turns every switch on; iOS hides which reads were refused, so a footnote says a refused type sends nothing and where to change it. Refused or unavailable, the switch goes back with "Impossible d'activer Santé" and where to allow it in Réglages. Once one is on: "Dernier envoi", "Envoyer maintenant", and "Tout désactiver et l'effacer du hub" (asks first). Unpairing also has the hub forget it. The row's value reads "2 sur 8 activés" |
| **Journal alimentaire** | Targets, read-only: "100 à 125 g · 2 300 à 2 500 kcal, réglées côté serveur" |
| **Sessions** | "Afficher les automatisations" default; upload state per computer ("mac : envoyé il y a 5 min"). While the hub serves `sessions_remote` (hub-api.md §8.4), "Piloter depuis Lineup": one switch per computer ("Piloter les sessions depuis Lineup"), its status glyph and one line from what the hub says: "Prêt", "Hors ligne · vu il y a 5 min", "Désactivé dans l'app", "Aucun runner appairé : appairez `session_remote.py` sur cet ordinateur.", "L'ordinateur ne l'a pas autorisé : lancez `session_remote.py on` dessus." The footer says both sides must allow it. A switch applies at once; a refusal goes back with its reason in words under the section ("Cet appareil a été appairé avec un code de navigateur…" for `403 untrusted_pairing`, "Ce navigateur n'a pas de clé d'accès…" for `no_passkey`) |
| **Assistant** (the name set on the hub) | First, "Discussion principale" (`GET/PUT /main-channels`, while the hub serves `main_channels` and has two chats set up at least): one switch per configured chat (Lineup, WhatsApp, Telegram, or one a later hub adds, with its label), several may be on; footer "<name> t'écrit et te pose ses questions ici. La première réponse compte." The last one on is disabled, "Il en faut au moins une." under it (VoiceOver reads it as the hint); a chat not set up is greyed, "Pas configuré" and the hub's `missing` line. A switch applies at once; refused, it goes back with a toast. Then three screens. "Relances": on/off, default wait (1 to 30 days), each follow-up with its status and day, "Changer le jour", "Laisser tomber". "Sentinelle": the rules with their switches and what each lacks, the latest alerts, the devices on the network ("Je le connais", "Inconnu", "Renommer", "Oublier"). "Autorisations": on/off, "Proposer après" (2 to 10 validations), the active grants with "Retirer", what is being counted ("2/3 validations"), the declined ones with "Autoriser". "Envoi des mails" (while the hub serves `mail_send`): "L'assistant envoie un mail seulement après que tu as touché Envoyer sur ce mail précis…", one switch per mailbox (off by default; greyed with the hub's `why` where it cannot send), "10 mails par heure au plus · 10 s pour annuler après ta touche", then the sends of the last 30 days (subject, recipients, Envoyé / Pas envoyé / Annulé, the mailbox, when, the files, where the copy and the draft went) |
| **Sécurité** | "Verrouiller l'espace Pro avec Face ID" (off; Touch ID on Mac). This device's name. "Cet ordinateur est : mac / windows / aucun" (Mac only; used for "À toi") |
| **Appareils** | Paired devices with last seen and "Révoquer"; "Appairer un appareil"; uploader tokens listed apart as "Envoi des sessions · mac, windows" |
| **Données** | "En attente d'envoi (2)" (the outbox: each item with "Réessayer" and "Abandonner"), cache size, "Vider le cache", sources and their freshness |
| **Apparence** | Système / Clair / Sombre. Mac list density: Compact / Confortable |
| **Mises à jour** (while the hub is at API level 2 or more, hub-api.md §24; `404 not_found` reads "Les mises à jour ne sont pas sur ce serveur") | "Version en cours", "Dernière version" with its notes in the app's language (or "Aucune mise à jour disponible"), "Dernière recherche" and "Rechercher une mise à jour" (`POST /updates/check`, at most every 15 minutes on the server). An older server's `404` reads `GET /updates` instead and counts as no search: the button gives way to "Ce serveur cherche les versions une fois par jour ; la recherche immédiate arrive avec la version 1.6.0.", kept on this device for that server version (an update brings the button back). "Quand une version sort": Demander à chaque fois / Installer automatiquement / Ne jamais chercher (`PUT /updates`). "Installer <version>" (`POST /updates/install`) becomes the live steps "Téléchargement de la version", "Redémarrage", "Vérification qu'elle répond", followed through the server's restart, then "Mise à jour vers <version> terminée", or that the server went back to the version before, failed or needs a look. The server keeps that last status for good, so it shows only while it is news: an install this app followed, a status whose `at` is less than 24 h old (never one without `at`), or a failed install whose release is still the one offered. A `409` is said by its code: `not_latest` (read again), `not_set_up` (updated by hand, no Install), `busy`. Back in the foreground, at most every six hours, the app reads the updates, asks the server to look (not with "Ne jamais chercher") and offers a release that is newer and installable in a sheet: its notes, "Installer", "Pas maintenant" (kept per version on this device). Never over another sheet or cover |
| **À propos** | Version, server host, "Copier le diagnostic", "Désappairer cet appareil" (dialog; clears the Keychain token and the cache) |

## 10. States

| Situation | Treatment | Copy |
|---|---|---|
| First load, no cache | 3 to 6 `SkeletonRow`s per section (redacted placeholders, slow shimmer, none under Reduce Motion). No spinner page | none |
| Refresh with cache | Content stays. Pull to refresh on iPhone, the toolbar button spins on Mac | none |
| Offline, cache present | Banner, secondary, `wifi.slash` | "Hors ligne · données de 14:32" |
| Offline, no cache | `EmptyState` | "Hors ligne, et rien en mémoire pour l'instant." + Réessayer |
| Write while offline | Optimistic row with an `arrow.triangle.2.circlepath` mark; outbox | "En attente d'envoi" |
| Host action while offline | Disabled | "Indisponible hors ligne" |
| Row-level failure | The row reverts; toast | "Échec de l'envoi · Réessayer" |
| Empty | One sentence, secondary, top-aligned, at most one action. No illustration | Listed per screen |

**Error copy by status**

| Case | Copy and behaviour |
|---|---|
| 401 | "Cet appareil n'est plus appairé." (§9.2) |
| 404 on an item | "Introuvable : cet élément a peut-être été fermé sur un ordinateur." Then refresh and return to the list |
| 409, handoff runs by itself | "Ce handoff s'exécute seul : il se change sur l'ordinateur." |
| 409, host unreachable (Azure DevOps action) | "Depuis le PC Azure DevOps ou Azure DevOps uniquement." |
| 409, GitHub refused (`host_refused`) | "GitHub a refusé." as the toast title, GitHub's reason (`detail`, English) below it in secondary text. The item stays as it was |
| 503, host actions off (`disabled`) | "Actions GitHub désactivées sur le serveur." Approuver, Fusionner and Relancer are already disabled when `host_actions` is false |
| 412, changed elsewhere | "Modifié ailleurs entre-temps. Voici la dernière version." The form reloads the item and keeps the user's draft beside it; there is no overwrite button |
| 413 | "Trop volumineux. Raccourcis le texte ou réduis la photo." |
| 422 | The server's `detail`, shown inline under the field it names (`field`), else as a toast |
| 429 | "Trop de tentatives. Réessaie dans une minute." |
| 502 | "GitHub ne répond pas. Tes données restent celles de 14:32." Rappels and handoffs become read-only until it answers |
| 5xx, timeout | "Le serveur ne répond pas. Dernière synchro il y a 12 min." + Réessayer |
| No network | "Hors ligne." (or the outbox toast for a write) |

**Offline scope.** Cached on the device: programmes, recipes, guides and their images;
the last 8 weeks of logs; 30 days of meals with their photos; reminders; handoffs;
tasks; the last PR, run, issue and review snapshot; the session list. A transcript is
cached when opened. Workouts, the stepper and timers run fully offline. "Vider le
cache" erases the cached snapshots and images but keeps the writes waiting to be sent
and the local progress (a workout under way, checklists, timers); unpairing erases
everything but the device's preferences.

## 11. System surfaces

### 11.1 Notifications

French, short titles. Each type has a toggle. Updates to the same item replace each
other (collapse id per item); threads are per repo; grouped summary "3 mises à jour sur
widgets". Parked and acknowledged items never notify. Opening an item on one device
clears its notification on the others (silent push).

| Type | Space | Title / body | Actions | Level |
|---|---|---|---|---|
| `pr.attention` | Pro | "widgets #412" / "CI à réparer : build-validation a échoué" | Ouvrir · Acquitter · Reporter à demain · Envoyer à la session | active |
| `pr.comment` (humans only) | Pro | "widgets #412" / "Jane : « … »" | Ouvrir · Lu · Envoyer à la session | active |
| `pr.ready` | Pro | "widgets #412 est prête à fusionner" | Fusionner (unlock, then dialog) · Ouvrir | passive |
| `pr.final` | Pro | "widgets #412 fusionnée" | none | passive |
| `review.requested` | Pro | "Revue demandée" / "Jane · widgets #77" | Ouvrir | active |
| `run.failed` | Pro | "Pipeline échoué" / "widgets · deploy · main" | Ouvrir · Acquitter · Envoyer à la session | active |
| `deploy.waiting` (with `dev_deployments`) | Pro | "Déploiement en attente de ta revue" / "widgets · deploy · production" | Ouvrir (the deployment; the review is a tap there) | time-sensitive |
| `issue.updated` | Pro | "widgets #9" / "Nouveau commentaire de Jane" | Ouvrir · Ne plus suivre | passive |
| `handoff.new` | Pro | "Handoff de windows" / title | Ouvrir | active |
| `handoff.needs_you` | Pro | "windows attend ta réponse" / title | Répondre (text input) · Ouvrir | time-sensitive |
| `handoff.done` | Pro | "Terminé sur windows" / title | Lire | passive |
| `reminder.due` | Either | reminder title / first line of the details | Fait (or Fait pour aujourd'hui) · Dans 1 h · Demain | time-sensitive when it has a time |
| `meal.estimated` (off by default) | Perso | "Repas estimés" / "3 repas · 96 g prot" | none | passive |
| `chat.reply` | Perso | the assistant's name / the reply's first lines | Répondre (text input) · Ouvrir | active |
| `chat.proposal` | Perso | "3 actions attendent ton accord" | Ouvrir (the card) | time-sensitive |
| `timer.done` (local) | Perso | "Cuisson des pâtes : c'est l'heure !" | Arrêter · +1 min | alarm (AlarmKit) or time-sensitive |
| `workout.step` (local, background only) | Perso | "Travail · Squat gobelet · 12 répétitions" | none | time-sensitive |

- **Azure DevOps content never travels in a push.** The payload reads "Azure DevOps · une PR demande
  ton attention". A Notification Service Extension fetches the real text from the
  server when "Masquer les titres Azure DevOps" is off; with it on, the generic text stays.
- The Pro and Perso categories map to the Focus filter. The badge is the "À traiter"
  count in the chosen scope. Silent pushes refresh the cache and the widgets.
- Mac: the same notifications; a click opens the item in the main window.
- **Envoyer à la session** is there only when the hub offers `dev_to_session`. It needs
  the device unlocked and opens the item with the send sheet (red CI first, then the
  conflict, then the latest comment; the comment first for `pr.comment`); it sends nothing
  by itself.

### 11.2 Live Activities and Dynamic Island

- **Séance (`WorkoutActivity`).** Lock Screen: a phase colour bar, the phase label, the
  exercise name and amount, the countdown (system timer text, so it ticks without
  pushes), "Tour 2/3 · 4/9", "Ensuite · Pompes", buttons Pause and Suivant (App
  Intents). Reps step: "12 rép." and a "Fait" button. Dynamic Island compact: a
  phase-coloured ring (leading), the countdown (trailing); minimal: the ring; expanded:
  phase, exercise, countdown, next, the two buttons. It ends on "Séance terminée ·
  42 min" for 2 minutes; a tap opens the Bilan.
- **Minuteurs (`TimersActivity`).** One activity for every timer: the soonest label and
  countdown, up to three others as small labelled countdowns, then "+2". At expiry it
  turns orange with "Arrêter" and "+1 min".
- Both appear in StandBy, on a paired Watch's Smart Stack and through iPhone mirroring
  on the Mac, with no extra work.

### 11.3 Widgets

Parameter "Espace" (Tout / Pro / Perso) where it applies. Pro titles are
`privacySensitive` (redacted when locked). Azure DevOps titles follow "Masquer les titres
Azure DevOps". Widgets support the tinted and clear Home Screen modes (status keeps its
symbol), show their data time when older than 1 h ("14:32") and read "Appaire l'app"
when unpaired.

| Widget | Sizes | Content |
|---|---|---|
| **À traiter** | small, medium, large; Mac desktop | Small: the count in SF Rounded and the sentence. Medium / large: 3 / 6 `ItemRow`s; reminder rows have an interactive "Fait" checkbox. Large adds the freshness line |
| **Rappels du jour** | small, medium | Due and next reminders with an interactive "Fait" |
| **Repas** | small, medium | The two band gauges, "68 / 100 à 125 g"; medium adds a "Photo" button |
| **Séance** | small | The week as seven dots, "2 séances", and "Reprendre · Séance A" or the next session with "Commencer" |
| Lock Screen circular | accessory | The "À traiter" count with a tone ring, or the protein gauge |
| Lock Screen rectangular | accessory | The next reminder, or "2 PR à traiter" |
| Lock Screen inline | accessory | "3 à traiter · prochain rappel 14 h" |
| Controls (Control Center, Action button, Lock Screen) | control | "Photo du repas", "Nouveau rappel", "Reprendre la séance", "Minuteur 5 min", "Parler à <name>" (§11.4) |

### 11.4 App Intents, Siri, Shortcuts, Spotlight

"Photo du repas", "Noter un repas", "Nouveau rappel", "Marquer un rappel comme fait",
"Démarrer la séance <programme>", "Lancer un minuteur de <durée>", "Ouvrir la PR
<numéro>", "Qu'est-ce qui m'attend ?" (spoken summary: the Today sentence and the top
three rows), "Chercher dans mes sessions". Core Spotlight indexes programmes, recipes,
guides, reminders and session titles.

**A message to the assistant** (`AskAssistantIntent`, iPhone, iPad and Mac, while the hub
serves `chat`). "Dis Siri, demande à Lineup", "Dis à Lineup", "Message pour Lineup" (English:
"Ask Lineup", "Tell Lineup", "Message for Lineup"; `AppShortcuts.xcstrings`). A phrase
cannot carry free text, so Siri asks "Que veux-tu dire à <name> ?". The message goes to the
app's chat (§7.13); Siri waits up to 20 s and says the reply (markdown read plain, at most
600 characters, the reply as a snippet too). Longer: "C'est envoyé. <name> te répond dans
Lineup.", and the `chat.reply` push follows. No network: the message waits on the device
and leaves later. Actions the reply proposes are never approved by voice: Siri says how
many wait and offers to continue in the app, which opens the chat on the card. Sending works
from the Lock Screen, hands-free; on a locked device (iPhone: protected data unavailable;
Mac: a locked session) Siri never says or shows the reply, whatever the settings: "C'est
envoyé, je te réponds dans Lineup.", and the reply comes as the usual push. The message
carries `locked: true` (hub-api §20.3): that turn reads, and every write it leads to waits
on a card for a tap, standing approvals included. Each message sent in the app donates the
intent, without its words, so Siri and Spotlight suggest it.

- **The assistant's own name.** Apple lets App Shortcut phrases name only the app. A build
  may add one synonym, fixed at build time: `LINEUP_ASSISTANT_NAME` writes it as
  `INAlternativeAppNames` (`Config/assistant-name.sh`), so "Dis Siri, demande à <name>"
  works. For any other name, the assistant's card (the chat's title) has "Parler avec Siri": a sheet with
  the phrases that work, then four steps to make a personal shortcut named after the
  assistant (Shortcuts app, the "Envoyer un message à l'assistant" action, its name, "Dis
  Siri, <name>"), with Apple's Shortcuts link (iPhone) or a button opening Shortcuts (Mac).
  No app can create that shortcut itself; the sheet says what to do and does not pretend.
- **Control "Parler à <name>"** (Control Center, the Lock Screen, the Action button): opens
  the chat with a hands-free voice message already recording. The request goes through the
  App Group (`VoiceRequest`, 30 s), never through a link, so no link can turn the
  microphone on.

### 11.5 Mac menu bar extra

- **Icon**: template glyph `tray.full` with a badge whose shape and colour follow the
  dev pane's band tone: a red filled badge with the count when a PR or a run needs
  Sam; a yellow dot for a review request, a watched running build, an updated issue or
  a broken source; a green dot when a PR can merge; nothing otherwise. While a timer
  runs, the title shows its countdown ("4:12"); a ringing timer shows an orange bell.
- **Popover** (`MenuBarExtra`, window style, 360 × 480, keyboard navigable):
  1. A field (the palette engine; "rappel demain 9h appeler le comptable" creates a
     reminder after a preview row; Return on an item opens it in the main window).
  2. The Today sentence.
  3. "En cours": timers and workout with pause and stop.
  4. "À traiter": up to five rows; inline actions on hover or focus (Ouvrir, Acquitter,
     Fait) and the keys A / E / S.
  5. "Aujourd'hui": next reminders, the meal line.
  6. Footer: `ScopePicker`, freshness chips, "Actualiser", "Ouvrir Lineup", "Réglages…".
- ⌥ click on the icon opens the app directly. The global hotkey toggles the popover.

## 12. Design tokens

Colours live in the asset catalog (`HubDesign`) with light, dark and increased-contrast
variants. Views use tokens, never hex. Everything not listed uses semantic system
colours (`label`, `secondaryLabel`, `tertiaryLabel`, `separator`, `systemBackground`,
`systemGroupedBackground`, `secondarySystemGroupedBackground`, `quaternarySystemFill`).

### 12.1 Colour

| Token | Light | Dark | High contrast (light / dark) | Use |
|---|---|---|---|---|
| `tint` | `#5856D6` | `#7D7AFF` | `#3634A3` / `#A5A3FF` | The only interactive colour: buttons, links, selection, unread dot |
| `status.attention` | `#FF3B30` | `#FF453A` | `#D70015` / `#FF6961` | Needs you, failed |
| `status.pending` (fill, glyph) | `#FFCC00` | `#FFD60A` | `#B25000` / `#FFD426` | Running, review, stale |
| `status.pendingText` | `#A04800` | `#FFD60A` | `#8A3E00` / `#FFD426` | Text in a pending state (never white on yellow); `#B25000` gave 4.43:1 on the stale banner's amber wash over the grouped background |
| `status.ok` | `#34C759` | `#30D158` | `#248A3D` / `#30DB5B` | Passed, mergeable, in the band |
| `status.okText` | `#1E7B34` | `#30D158` | `#14602A` / `#30DB5B` | Text in an ok state |
| `status.quiet` | `secondaryLabel` | `secondaryLabel` | system | Acked, parked, final, waiting for others |
| `phase.work` | `#FF7A1A` → `#FF375F` | same | same | Runner work phase, ring, Live Activity |
| `phase.rest` | `#30D5C8` → `#0A84FF` | same | same | Runner rest phases |
| `phase.prepare` | `#8E8E93` → `#636366` | same | same | "Prêt ?" step |
| `runner.bg` | `#0B0C10` | `#0B0C10` | same | Runner and photo viewer (always dark) |
| `runner.text` | `#F5F6F8` | `#F5F6F8` | `#FFFFFF` | Text in the runner |
| `domain.sport` | `#E8590C` | `#FF7A1A` | `#B54708` / `#FF9A4D` | Symbol tint, sport data marks |
| `domain.meals` | `#248A3D` | `#34C759` | `#14602A` / `#5BDB7C` | Meals symbol, gauge in the band |
| `domain.recipes` | `#00877E` | `#00C7BE` | `#00635C` / `#5DE0D9` | Recipes symbol, stepper primary button |
| `domain.guides` | `#007AFF` | `#0A84FF` | `#0040DD` / `#409CFF` | Guides symbol |
| `domain.reminders` | `#C76A00` | `#FF9F0A` | `#8A4A00` / `#FFB340` | Reminders symbol |
| `domain.handoffs` | `#AF52DE` | `#BF5AF2` | `#8944AB` / `#DA8FFF` | Handoffs symbol |
| `assistant.fill` | `#5E5CE6` at 10% | `#5E5CE6` at 18% | outline 1 pt `tint` | the assistant's estimate block |
| `assistant.text` | `#4B49C8` | `#A5A3FF` | `#3634A3` / `#C4C2FF` | Estimate block label |
| `wash.perso` | `#FF7A1A` at 8% → clear over 220 pt | `#FF7A1A` at 12% → clear | none | Under the large title of Perso roots |
| `gauge.band` | `label` at 10% | `label` at 16% | `label` at 30% + 1 pt outline | Target band behind a gauge fill |
| `gauge.under` | `secondaryLabel` | `secondaryLabel` | `label` | Gauge fill under the band |
| `gauge.over` | `status.pending` | `status.pending` | same | Gauge fill over the band |
| `effort(n)`, n = 1…10 | `hsl(h, 70%, 40%)` | `hsl(h, 70%, 52%)` | lightness 32% / 60% | `h = 140 − (n − 1) × 140 / 9`. The number is always shown |
| `timer.alarm` | `#FF9500` | `#FF9F0A` | `#C93400` / `#FFB340` | Expired timer |

The knowledge map adds the `map.*` and `kb.*` tokens, listed in §7.12.12.

Rules: the tint is the only colour on controls. Domain colours tint symbols and data
marks, never buttons or body text. Status colours mean nothing else and always come
with a symbol and a word. Gradients appear only in the ring, the Live Activity bar and
the effort track.

### 12.2 Typography

System text styles only, so Dynamic Type applies everywhere. SF Pro for the UI; **SF
Pro Rounded** for numbers that are the content and for Perso titles; **SF Mono** for
refs.

| Role | Text style | iOS pt | macOS pt | Design and weight |
|---|---|---|---|---|
| Today sentence | `.largeTitle` | 34 | 26 | bold; rounded in Perso scope |
| Root title | `.largeTitle` | 34 | 26 | bold; rounded on Perso screens |
| State sentence (PR), stepper step text | `.title2` | 22 | 17 | semibold / regular, 1.25 line spacing for step text |
| Section title, card title | `.title3` / `.headline` | 20 / 17 | 15 / 13 | semibold |
| Row title | `.body` | 17 | 13 | regular; semibold when unread |
| Body, transcript | `.body` | 17 | 13 | regular |
| Row context | `.subheadline` | 15 | 11 | regular, secondary |
| Chips, footnotes | `.footnote` | 13 | 10 | regular |
| Kicker, section header | `.footnote` | 13 | 10 | semibold, secondary (not uppercase for the date kicker; uppercase with 0.5 pt tracking for list section headers) |
| Meta, age, freshness | `.caption` | 12 | 10 | regular, monospaced digits |
| Refs (repo, `#`, branch, command, check name, tool name) | matching style | | | monospaced |
| Gauge values, counts, effort number | `.title2` | 22 | 17 | rounded, semibold, monospaced digits |
| Runner clock and reps number | 28% of the ring diameter (about 92 pt on iPhone, up to 160 pt on Mac) | | | rounded, light (clock) / semibold (reps), monospaced digits |

Floor: 11 pt on iOS, 10 pt on Mac. French runs about 20% longer than English: a row
title truncates at the tail, a branch name in the middle, a button never truncates (it
wraps or stacks icon over label).

### 12.3 Spacing, sizes, radius, elevation, materials

- **Spacing (pt)**: 2, 4, 8, 12, 16, 20, 24, 32, 48. Screen margin 16 (iPhone), 20 (Mac
  detail). Card padding 16. Section spacing 24. Row vertical padding 10 (regular), 6
  (compact).
- **Sizes**: touch targets 44 × 44 pt minimum; Mac rows 28 pt (compact) or 36 pt
  (comfortable); runner controls 60 pt and an 84 pt main button; stepper buttons 60 pt
  high; effort track 56 pt high; thumbnails 56 pt; status glyph 20 pt; unread dot and
  space marker 6 pt; ring stroke 9 pt.
- **Radius (continuous corners)**: 8 (thumbnails, code blocks), 12 (controls, fields,
  small cards), 16 (cards, prompt blocks, images), 22 (hero cards: totals, `PersoHero`,
  runner exercise block), capsule (chips, pills, toasts). Nested radius = outer radius
  minus padding.
- **Elevation**: none in lists. Cards separate by background level. One soft shadow
  (y 4, blur 16, black 12%) for floating elements: toast, effort bar, palette. The
  ring's glow (blur 18, phase colour at 35%) is the only decorative light.
- **Materials**: system bars, tab bar, sidebar, sheets, the Now bar, the palette and
  the menu bar popover use the system materials as shipped (Liquid Glass on the target
  OS). `.regularMaterial` only for overlays on content: toast, effort bar, runner
  control row. No custom blur.
- **Appearance**: light and dark are both first-class and follow the system (or the
  Apparence setting). The runner, the Bilan and the photo viewer are always dark.
- **Icons**: SF Symbols only, hierarchical rendering, weight matched to adjacent text.

### 12.4 Components (names in `HubDesign`)

`ItemRow`, `StatusGlyph`, `SpaceMarker`, `ScopePicker`, `FreshnessChip`, `SourceBanner`,
`UndoToast`, `Chip`, `SkeletonRow`, `EmptyState`, `CheckRow`, `ChangeTimeline`,
`PromptBlock`, `ToolSummaryLine`, `MarkdownText`, `CommandPalette`, `NowBar`,
`TimerRow`, `TimerButton`, `MiniRing`, `PhaseRing`, `RunnerControls`, `EffortTrack`,
`EffortBar`, `EffortSheet`, `EffortPill`, `RoundPicker`, `FeelingPicker`, `WeekStrip`,
`LogCard`, `ExerciseRow`, `ChecklistCard`, `StepCard`, `BandGauge`, `MealCard`,
`EstimateBlock`, `MomentPicker`, `PersoHero`, `PhotoViewer`, `AdaptivePanes` (§19.3),
and for Savoir `NoteCard`, `NoteRow`, `TypeGlyph`, `MapLegend`, `MapLabel`,
`MapControls` (§7.12.12).

Lists are system `List`s (inset grouped for hubs and forms, plain for feeds). Segmented
controls, steppers, date pickers, menus, dialogs and swipe actions are the system ones.

## 13. Motion, haptics, sound

### 13.1 Motion

| Moment | Motion |
|---|---|
| Navigation, sheets, covers | System transitions, untouched. Programme to runner uses the system zoom transition from the button; meal photo and exercise image zoom from the thumbnail |
| Row cleared | Slides out with the system delete animation (200 ms); the toast rises above the tab bar |
| Today sentence, counts, gauges, countdowns | `contentTransition(.numericText)` |
| Ring progress | Linear with time |
| Runner step change | Wash and gradient cross-fade (400 ms); the exercise block swaps with a 16 pt slide and fade (spring, response 0.35, damping 0.8) |
| Countdown 3, 2, 1 | Digits scale 1.0 → 1.06 → 1.0 in 180 ms |
| Reps step | The ring breathes, scale 1.00 to 1.02 at 0.25 Hz |
| Effort bar | Slides up with the same spring; a 2 pt line drains |
| Gauge fill | From 0 on first appearance (600 ms ease-out), then only on change |
| Expired timer | Wiggle ±3°, three cycles, repeated with the alarm |
| Bilan completed | The ring closes and pulses once (scale 1.0 → 1.04 → 1.0, 500 ms) |
| Launch, list entrance | None |

**Reduce Motion**: cross-fades replace slides, zooms and springs; no beat, breathing,
wiggle or pulse (the orange state and a bell symbol remain); the shimmer stops; the ring
still progresses.

### 13.2 Haptics (iPhone; all follow the "Haptique" setting)

| Event | Feedback |
|---|---|
| Segmented change, chip toggle, round pill, scope change | selection |
| Effort track, each integer crossed | light impact; heavier at 10 |
| Fait, Acquitter, Mettre de côté, save | light impact, then success on confirmation |
| Merge, approve, session saved | success notification |
| Failure, validation error | error notification |
| Destructive dialog shown | warning notification |
| Runner: work starts | two heavy impacts 100 ms apart |
| Runner: rest starts | one soft impact |
| Runner: 3, 2, 1 | rigid impact at 0.6 intensity |
| Runner: reps "Fait" | medium impact |
| Session complete | Core Haptics pattern: three rising taps |
| Timer expired | warning notification, repeated every 2.5 s with the alarm |

On Mac the runner's sound cues stand in for haptics; sliders and steppers use
trackpad alignment feedback.

### 13.3 Sound

Short synthesized tones shipped as audio files, at the PWA's pitches: work bell 1046
Hz, rest double tone 587 Hz, countdown 784 Hz, alarm triple 988 Hz. Speech through the
system synthesizer in fr-FR at a rate equivalent to 1.05. Speech is skipped while
VoiceOver is speaking.

## 14. Accessibility

- **Dynamic Type** up to AX5 on every screen. Rows stack at accessibility sizes
  (`ViewThatFits`); chips wrap; the week strip becomes a vertical list; the
  `FeelingPicker` becomes a vertical list of five rows; the runner keeps the clock at
  full size and moves chips and "Ensuite" into a scroll area. Controls never shrink
  below their size in §12.3.
- **VoiceOver.**
  - A row is one element: "widgets, pull request 412, CI à réparer, il y a 2 heures,
    non lue." Custom actions mirror the swipe actions.
  - Status glyphs, space markers and CI marks have labels. Stale data is spoken:
    "Données Azure DevOps d'il y a 3 heures."
  - The ring is a timer element that announces the phase changes, "10 secondes" and
    "3, 2, 1" only. Controls: "Exercice précédent", "Pause", "Fait, exercice suivant",
    "Exercice suivant".
  - The effort track is an adjustable element: "Ressenti, 7 sur 10, Dur". Pills:
    "Tour 1, effort 7".
  - Gauges: "Protéines, 86 grammes, sous la cible de 100 à 125."
  - Week strip days: "Mardi 24, une séance". Transcript: rotor headings per prompt.
- **Colour independence**: glyph and word for every status; the phase is named in the
  ring; the effort number is always shown; gauges state the band in words. Text
  contrast is at least 4.5:1 (pending and ok text use their darker text tokens in
  light mode). Increased Contrast swaps tinted fills for outlined ones. Differentiate
  Without Colour adds a ring to the week-strip dots.
- **Targets**: 44 × 44 pt on iOS, including round checkboxes and pills (expanded hit
  areas). Every swipe action also exists in the context menu and the detail screen. No
  hover-only or long-press-only action.
- **Keyboard**: Full Keyboard Access everywhere, visible focus rings, logical tab
  order, every action in a menu.
- **Voice Control**: icon-only buttons carry labels ("Pause", "Exercice suivant",
  "Photo du repas").
- **Hearing and silent contexts**: every sound cue has a haptic and a visual twin; the
  Live Activity mirrors the phase.
- **Reduce Transparency**: materials fall back to solid bar colours.
- **Text selection** is on in transcripts, handoff bodies, PR descriptions, error
  lines and recipe steps.
- **Language**: `fr` for dates, numbers ("2 380 kcal", "9 h 00") and plurals (string
  catalogs). User content keeps its language; a text run known to be English (a PR
  title) is tagged so VoiceOver switches voice.

## 15. Scope

**In v1**: everything above, on iPhone, iPhone Duo (both poses, §19) and Mac. For
Savoir, the V1 list of §7.12.14.

**After v1** (designed for, not built first): "Progression" per exercise (Swift Charts:
load and effort over time); pinned sessions; a "Tendances" strip in Historique;
menu-bar-only mode; a pipeline Live Activity; an Apple Watch app; Azure DevOps host
actions through a queue the PC executes; signed handoffs written by the server so
"Confier à Claude" can run by itself; the V2 list of Savoir (§7.12.14). The decisions
behind this split are recorded in §18.

## 16. Coverage of the Guides PWA inventory

Every inventoried feature of the web app and the screen that now carries it. The PWA itself
is retired: its address (`/guides/<token>/`) redirects to the Lineup web app
(docs/guides.md).

| Inventory item | Covered in |
|---|---|
| Home: date kicker | §5 (kicker) |
| Home: Journal tile with camera quick action and its three subtitles | §7.1 (Journal row), §5 (meal line) |
| Home: Sport tile always shown, empty subtitle | §7.1 |
| Home: Recettes and Guides tiles shown only when non-empty, with counts | §7.1 |
| Home: Claude Code tiles Rappels and Handoffs | §6.1 (Pro hub), §7.1 (Perso Rappels) |
| Home: offline line "les guides gardés s'ouvrent quand même" | §7.1 |
| Category list per kind, subtitles (sessions joined / "N étapes · durée") | §7.2, §7.7 |
| Sport page: History tile | §7.2 |
| Category empty and offline texts | §7.2, §7.7 |
| Workout overview: title, description, chips "N séances" and equipment | §7.2 |
| Workout overview: "Reprendre" under 6 h | §7.2, §7.1 (`PersoHero`) |
| Workout overview: session cards, estimated duration, exercise count, notes | §7.2 |
| Workout overview: circuits, "× N tours", rest info, notes, numbered exercises, thumbnails | §7.2 |
| Exercise sheet | §7.2 |
| "Commencer la séance" drops the saved run | §7.2 (dialog) |
| "Dernières séances": "+ Séance faite", "Historique", last 10 logs | §7.2 |
| Recipe / guide overview: kicker, chips, start / resume button | §7.7 |
| Checklist "Ingrédients" / "Matériel" grouped, struck through, "Tout décocher", stored per guide | §7.7 |
| Steps card with timer buttons and the label rule | §7.7 |
| Player: timeline construction (prepare, work, rests, precedence, skipped zero rests) | §7.3 |
| Player: phase labels and colours | §7.3, §12.1 |
| Player: ring with gradient stroke and elapsed fraction | §7.3 |
| Player: chips (circuit, round, index) | §7.3 |
| Player: reps display (leading integer, unit, "Go"), pulsing ring | §7.3 |
| Player: upcoming exercise during rest, "À suivre" | §7.3 |
| Player: name, amount, load, cues, image | §7.3 |
| Player: "Ensuite" card and last-exercise text | §7.3 |
| Player: progress bar | §7.3 |
| Player: announce (bell, haptic, speech) for work and rest | §7.3 (Cues) |
| Player: 3-2-1 beeps and beat, auto-advance | §7.3 |
| Player: previous / main / next, ✓ on reps, pause and resume, count-up chrono | §7.3 |
| Player: state and persistence, 6 h resume | §7.3 |
| Player: "Fin" confirm and finish; next past the last step | §7.3 |
| Player: wake lock | §7.3 (screen stays awake), §7.7 |
| Effort sheet: RPE 1 to 10, tap anywhere, words, hue, scale row | §7.3 (`EffortBar`, effort sheet) |
| Effort sheet: quick notes, free note, Passer / Noter, toast, replace same round | §7.3 |
| Effort sheet: auto-close behaviour | §7.3 (replaced by the rest-long bar and the "À noter" queue) |
| Bilan: bells, haptic, speech, titles and kicker | §7.4, §7.3 (Cues) |
| Bilan: chips, rounds stepper with `roundsDone` | §7.4 |
| Bilan: per-exercise done, reps, load, effort | §7.4 |
| Bilan: global feeling (five levels), notes | §7.4 (`FeelingPicker`, words instead of emoji) |
| Bilan: Enregistrer / Ne pas enregistrer, clears the run | §7.4 |
| Offline send of logs, retried at launch, toast | §7.4, §9.3 (outbox), §10 |
| Cooking stepper: counter, progress, title, text, picture, timer, previous / next, "Terminé" | §7.7 |
| Cooking stepper: saved index, wake lock, "Bon appétit !" toast | §7.7 |
| Food journal: day title rule, day navigation, forward disabled at today | §7.10 |
| Food journal: totals card, gauges against bands, fat and carbs chips, status lines | §7.10 |
| Food journal: add row (photo, pencil) | §7.10 |
| Food journal: meal card (photo, moment, time, trash, text, estimate block) | §7.10 |
| Food journal: empty text | §7.10 |
| Food journal: "Jours précédents" tiles | §7.10 |
| Meal sheet: titles, time, photo preview or picker, five moments and default rule, text limit, buttons, validation | §7.10 |
| Meal photo: resize 1600 px, JPEG 0.82, local date | §7.10 |
| Photo viewer | §7.10 |
| Meal delete with confirmation | §7.10 (undo toast) |
| Desserts noted with lunch or dinner | §7.10 (footnote) |
| Targets and gauge rule (`hi × 1.25`, under / in / over) | §7.10, §12.1 |
| History: Jour / Semaine, stepping, forward disabled | §7.5 |
| History: week strip with dots, today, future days | §7.5 |
| History: summary chips, grouping, empty texts | §7.5 |
| History: log card (title, line, feeling, chips, circuits, exercises, effort pills, notes) | §7.5 |
| History: "Semaines précédentes" (12), add button | §7.5 |
| Add a finished session: programme and session chips | §7.6 |
| Edit a logged session: prefilled form, delete, kickers | §7.6 |
| Log form: date, time, duration, round picker and `tapRound`, per-exercise fields, effort pills with Effacer / Noter, feeling, notes | §7.6 |
| Log form: `plannedLog`, payload rules, source `later`, server-derived day | §7.6 |
| Log form: save navigation and toasts, delete confirm and toast | §7.6 |
| Reminder list: "+ Nouveau rappel", sections En cours / À venir / Expirés with the note | §6.5 |
| Reminder tile subtitle parts | §6.5 |
| Reminder form: fields, repeat options from the start date, existing custom values | §6.5 |
| Reminder validation and `on` format | §6.5, `docs/hub-api.md` |
| Reminder closing: done, done today, stop, delete | §6.5 |
| Reminder read-only `where` and `machine`; no-front-matter rule | §6.5 |
| Handoff list: "+ Nouveau handoff", newest first, subtitle | §6.6 |
| Handoff detail: chips, editable title and body, read-only when it runs by itself, delete in both cases | §6.6 |
| New handoff: fields, repo format, unsigned | §6.6 |
| Run status labels | §6.6 |
| Timers tray across pages | §7.9 (Now bar), §7.8 |
| Timers: storage by end instant, no duplicate key and its toast | §7.8 |
| Timers: mini ring, label, guide title, countdown, pause / resume, cancel | §7.8 |
| Timers: expiry toast, speech, orange wiggle, repeating alarm until dismissed | §7.8 |
| Timers: ring again when the app returns | §7.8 (now rings while locked) |
| Toast | §4.4 (`UndoToast`), per screen |
| Sheet layers | §3.2 |
| Splash | System launch screen with the app mark (no custom animation) |
| Confirm dialogs | §3.2, §4.4 |
| Sound toggle, beeps, speech, haptics | §7.3, §9.3, §13 |
| Header back button, title on scroll, slide direction | §3.1 (system navigation) |
| Error codes shown with French messages (404, 409, 413, 422, 502) | §10 |
| Offline reading of visited guides | §10 (offline scope) |
| Local state keys (`sound`, `run:`, `pending-logs`, `check:`, `cook:`, `timers`) | §7.3, §7.4, §7.7, §7.8, `apple/ARCHITECTURE.md` §5 |
| Light and dark appearance, reduced motion | §12.3, §13.1 |
| PWA manifest, icons, service worker, URL token | Not carried over: replaced by the native app, its cache and device pairing (§9.1) |

## 17. Pain points of the PWA and where they are fixed

| # | Pain point | Fix |
|---|---|---|
| 1 | Flat home, no Pro/Perso, no overview, no search | §2, §5, §8 |
| 2 | Alarms and timers silent when locked | §7.8, §11.2 |
| 3 | Player depends on audio | §7.3 (playback session, haptics, Live Activity) |
| 4 | Effort sheet timing opaque | §7.3 (`EffortBar`), §7.4 ("À noter") |
| 5 | Estimates agent-only, no state | §7.10 (estimate states, correction) |
| 6 | Meal logging minimal | §7.10 (edit, 7-day strip, calendar) |
| 7 | History without progression | §7.2 ("Dernières fois"), §15 (Progression) |
| 8 | Slow lists, no skeleton, generic errors | §10, server cache |
| 9 | `confirm()` for destructive actions | §4.4, §6.6 |
| 10 | Reminder form gaps | §6.5 (Personnalisé, Heures) |
| 11 | No skip in a workout | §7.3 ("Passer cet exercice"); programme editing stays with the assistant |
| 12 | Token in the URL | §9.1 (pairing, Keychain) |
| 13 | Time-zone drift | §7.6, §7.10 (explicit zone) |
| 14 | Personal data in the web cache | §10 (private store, cleared on unpair) |
| 15 | No timers list | §7.8 |

## 18. Decisions

**Recorded** (2026-11-27):

1. **Name and icon.** The app is **Lineup**: product name, display name, bundle id
   `org.example.lineup`, app group `group.org.example.lineup`, keychain group
   `org.example.lineup`. The icon sources are in `apple/Branding/`
   (`apple/ARCHITECTURE.md` §3.1). Code names keep "Hub".
2. **No server-signed handoffs in v1.** A note written by the app is unsigned and never
   runs by itself; "Confier à Claude" and "Nouveau handoff" keep their footnote (§6.3,
   §6.6). A reply from the app does not start a run again either: the reply changes the
   signed text, so the server drops the broken signature and the run waits for a computer
   to sign it and answer it there (API §6.2, §6.6 above). Giving the server a signing key
   the computers trust would let the app's reply queue the run, and stays a later security
   decision.
3. **Azure DevOps host actions are hidden in v1.** Approuver, Fusionner and Relancer do not
   appear on an Azure DevOps PR or run (§6.3). A queue executed by the PC is possible later.
4. **The one-time `space:` pass over the existing reminders is prepared as a script and
   not run.** It ships with backend item B2, defaults to a dry run that prints what it
   would write, and waits for Sam to run it. Until then rule 6 of §2.1 guesses.
5. **An Apple Watch app is out of v1.** The Live Activities still show on a
   paired Watch's Smart Stack with no work (§11.2). HealthKit came after v1, read only, on
   iPhone and iPad, type by type, sent to the user's hub alone (§9.3, hub-api.md §32).

**Still open**

6. Savoir (§7.12.15): the name "Savoir", the iPhone entry (hub rows or a fifth tab),
   whether Azure DevOps-related fiches show on the phone, and the Pro/Perso pass over the
   fiches of `knowledge/` and `memory/`. The spec is written with the proposed answers.
7. iPhone Duo (§19.6): what could only be checked on the device.

## 19. iPhone Duo

Sam's phone is an iPhone Duo: a cover display when folded, a large inner display when
unfolded. Every screen works in both poses and keeps its state when the phone is folded
or unfolded in the middle of a task. The rule of §1 applies more than anywhere: the
system components carry the layout, the app adds no chrome of its own.

### 19.1 What the system does (checked on the simulator, iOS 27.2 SDK)

Checked on 2026-11-27 with a probe app (tab view, navigation stacks, toolbars, a sheet
and an `ArrangementView`) on the iPhone Duo simulator. How to reproduce is in
`apple/ARCHITECTURE.md` §9.

| Situation | What the system shows |
|---|---|
| **Folded** (cover display, 466 × 678 pt on the simulator) | A vertical **side strip** on the trailing edge, from top to bottom: the status items (time, network), the back button, the toolbar items of the top bar, the items of the bottom bar, the tab bar. Everything in it is an icon; titles and labels are dropped. The content takes the rest, about 380 pt wide, and extends to the top of the screen. The large title stays at the top leading corner. `toolbarVerticalEdge` is `.trailing` |
| **A sheet, folded** | The sheet covers the content column and the strip keeps only the status items. A toolbar item that has a title and no icon stays in a horizontal bar at the top of the sheet |
| **Wide, taller than wide** (626 × 890 pt, the inner display in portrait) | Ordinary iPhone chrome: navigation bar on top, tab bar at the bottom with its labels. `toolbarVerticalEdge` is `nil`. An `ArrangementView` with `.split.axes(.horizontal)` shows its primary view only |
| **Wide, wider than tall** (890 × 626 pt, the inner display in landscape) | The same horizontal chrome. The `ArrangementView` shows primary and secondary side by side, each with its own navigation bar; the tab bar floats at the bottom centre |

This corrects an earlier assumption of this project, that the strip belongs to the
unfolded pose: on the simulator it is the **folded** pose that gets it. Apple's guide
("Preparing your app for iPhone Duo") says the same, and adds that on the open inner
display the system may also stand the bars of a view up when that view sits in the
leading or trailing position (the detail of a split, a trailing sheet), while a sidebar,
a content column and an inspector keep horizontal bars. The app never decides this; it
only reads `toolbarVerticalEdge`.

Not checkable from the command line, so left for the device (§19.6): the real unfolded
pose (the simulator's inner display only lights from the Device Hub window), the
half-folded pose with its hinge region, and rotation of the cover display.

Sizes are never constants in code. The simulator reports 1398 × 2034 px for the cover
display and 2007 × 2853 px for the inner one; this spec uses 626 × 890 pt for the inner
display in portrait and 890 × 626 pt in landscape (871 pt wide inside the safe area).

### 19.2 Rules for every screen

1. **System containers only.** The root stays a `TabView` with a `NavigationStack` per
   tab, bars are filled with `.toolbar`, sheets and covers are the system ones. No
   custom tab bar, no hand-made strip, no test on the device model, the screen size or
   the pose. A layout may depend on three things only: the size of its container, the
   Dynamic Type size, and `toolbarVerticalEdge`.
2. **Every toolbar item has a title and an SF Symbol** (a `Label`), including
   "Annuler", "Enregistrer", "Fin" and "Modifier". An item without an icon cannot move
   into the strip, and one with a custom view never does. The system then shows the
   icon in the strip, the icon or the title in a horizontal bar, and both in the
   overflow menu.
3. **Order and budget.** Navigation first (the system adds Back; Close and Annuler use
   `cancellationAction`), then the one primary action (`confirmationAction` or
   `topBarPinnedTrailing`), then the others. Folded, the strip has room for Back and
   three items above the tab bar: a screen with more ranks them with
   `visibilityPriority` and the rest goes to the overflow menu (`ToolbarOverflowMenu`).
   Destructive and rare actions always start in the overflow menu.
4. **Custom controls leave the bar when it stands up.** The `ScopePicker` of
   Aujourd'hui is a segmented control, so it cannot go into the strip: when
   `toolbarVerticalEdge` is not `nil` it is drawn as the first row of the content,
   full width, under the title. Filter chips, day chevrons and the search scope bar are
   already in the content. Search fields use `.searchable` and go where the system puts
   them.
5. **Two panes only when the system gives them.** `AdaptivePanes` (§19.3) shows a list
   and its detail side by side when its container is wider than tall, which on the Duo
   is the unfolded phone held in landscape. In every other case there is one column
   and the detail is pushed, exactly as on any iPhone.
6. **A wide single column is still one column.** Unfolded in portrait, lists and forms
   take the width; reading text keeps its 680 pt maximum; cards that come in pairs sit
   side by side from 600 pt of container width (the two gauges of the totals card,
   session cards of a programme, the checklist beside the steps of a recipe).
7. **Overlays follow the content column.** The undo toast, the effort bar and the
   "Vue d'ensemble" button are placed inside the safe area of the content, so they
   never slide under the strip.
8. **Sheets.** Forms use the automatic placement. A sheet that acts as an inspector
   (the fiche of Savoir, the exercise sheet, the transcript outline, Minuteurs) asks
   for the trailing placement with `presentationPlacement(.trailing)`, so that on the
   open inner display it sits beside what it describes.
9. **Covers** (runner, Bilan, cooking stepper, photo viewer, onboarding) have no tab
   bar. Their large controls are part of the content and stay where they are in every
   pose; only their small top-bar items move into the strip.

### 19.3 `AdaptivePanes`

One component in `HubDesign`, used once per tab by the shell, over the tab's path in the
router (ARCHITECTURE §4.1):

```swift
AdaptivePanes(path: router.stack(for: tab), isList: \.isList) {
    HubScreen(space: .pro)
} destination: { route in
    RouteView(route: route)
}
```

- It wraps `ArrangementView { list } secondary: { detail }` with
  `.arrangementViewStyle(.split.axes(.horizontal))`. The list is the primary view, so
  it is the one that stays when there is room for one only.
- The path is everything the tab's root opened, in order. Its leading lists slide into
  the list pane, which shows the deepest one with Back to the one before (Pro, then
  Pull requests with Back to Pro); the first item after them is the detail pane; the
  rest is pushed on the detail pane's stack.
- Side by side, the list takes 44% of the width (320 pt minimum) and the detail the
  rest; each pane has its own `NavigationStack` and so its own bar. Tapping a row
  (`PaneLink`) replaces the detail instead of pushing. With nothing opened the detail
  pane shows an `EmptyState`: "Rien de sélectionné."
- Single, the whole path is one stack.
- The path lives in the router, not in view state. When the panes merge, the item
  becomes the top of the stack; when they split, it becomes the detail pane again and
  its list shows with the row highlighted.
- It is the root content of a tab, never inside a `NavigationSplitView`, a `List` or a
  scroll view, and it never contains the `TabView`. Features never nest one: their
  lists only place `PaneLink`s.
- `ArrangementView` and `toolbarVerticalEdge` exist from iOS 27.1. The deployment
  target is 27.0, so `AdaptivePanes` and the `ScopePicker` rule are the only two places
  with an `#available(iOS 27.1, *)` check; on 27.0 the app is a plain single-column
  iPhone app. On the Mac `AdaptivePanes` is not used: the Mac has its three columns.

### 19.4 Every screen, folded and unfolded

"Strip" lists what the system moves into the side strip when folded, under the status
items and above the tab bar (Back is always first on a pushed screen and is not
repeated). "Unfolded" gives the portrait layout, then the landscape one where it
differs.

| Screen | Folded (cover display) | Unfolded (inner display) | Strip, folded |
|---|---|---|---|
| **Aujourd'hui** (§5) | One column. `ScopePicker` is the first row. The sentence wraps on up to three lines | Portrait: one column, `ScopePicker` back in the bar. Landscape: `AdaptivePanes`, the inbox on the left, the selected item on the right | `plus` (compose menu), `gearshape` (Réglages) |
| **Pro hub**, **Perso hub** (§6.1, §7.1) | Inset grouped list; summaries on one line, truncated at the tail | Portrait: the same list, `PersoHero` at full width. Landscape: the hub is the list pane until a section is opened; the section's list then takes the list pane (Back to the hub) and its item the detail pane | `plus` (compose menu) |
| **Pull requests** (§6.2) | List, two-line rows; repo sub-headers stay sticky | Portrait: list. Landscape: list and PR detail side by side | Filter menu |
| **PR detail** (§6.3) | One column: header, state card, Nouveautés, CI, votes, description | Portrait: one column, 680 pt reading width. Landscape: the detail pane; CI and Nouveautés stay stacked (side by side only from 900 pt) | The primary action by state (Fusionner `arrow.triangle.merge`, Approuver `checkmark.seal`, Acquitter `bell.slash`, Ouvrir `safari`), then `ellipsis` with every other action |
| **Revues demandées, Pipelines, Issues** and their details (§6.4) | List; detail pushed | Portrait: the same. Landscape: list and detail side by side | List: nothing. Detail: the primary action (Approuver, Relancer `arrow.clockwise`, Ouvrir), `ellipsis` |
| **Rappels** list and detail (§6.5) | List with 44 pt checkboxes; detail pushed | Portrait: the same. Landscape: list and detail side by side | List: `plus` (Nouveau rappel). Detail: Fait `checkmark.circle`, `ellipsis` |
| **Reminder form**, **New handoff**, **Acquitter**, **Mettre de côté**, **Confier à Claude**, **Log form**, **Meal sheet**, **Corriger l'estimation** (sheets) | Sheet over the content column, one field per row; the segmented controls of "Confier à Claude" stack when they do not fit | Portrait and landscape: a centred sheet at the system's form width; the keyboard never covers the focused field | Annuler `xmark`, Enregistrer `checkmark` (or the sheet's own confirm: Créer le handoff, Noter) |
| **Handoffs** list and detail (§6.6) | List; detail pushed, chips wrap; the reply composer is pinned above the bottom edge of the content | Portrait: the same, 680 pt reading width. Landscape: list and detail side by side, the composer in the detail pane | List: `plus` (Nouveau handoff). Detail: Terminer `checkmark.circle`, Modifier `pencil` when editable, `ellipsis` |
| **Sessions** list and search (§6.7) | List with the search field; filter chips scroll horizontally | Portrait: the same. Landscape: list and transcript side by side | Filter menu; `plus` (Nouvelle session) with `sessions_remote` |
| **Transcript** (§6.7) | Reading column at full width; code blocks scroll horizontally; "Sommaire" is a sheet; with `sessions_remote`, the prompt cards and the composer at the foot | Portrait: 680 pt column, "Sommaire" as a trailing sheet. Landscape: the detail pane, with "Sommaire" still a sheet; the foot under the detail pane only | Sommaire `list.bullet`, find `magnifyingglass`, `ellipsis` (with "Droits accordés") |
| **Sport** home (§7.2) | List | Portrait: list. Landscape: list and programme side by side | `plus` (Séance faite) |
| **Programme** (§7.2) | Session cards stacked | Portrait: session cards in two columns. Landscape: the detail pane, cards stacked | Commencer `play.fill` (or Reprendre), `ellipsis` (Séance faite, Historique) |
| **Exercise sheet** (§7.2) | Sheet, image on top | Trailing sheet beside the programme | Fermer `xmark` |
| **Workout runner** (§7.3) | The portrait layout; ring diameter follows the content width; `EffortBar` above the controls | Portrait: the same with a larger ring (330 pt cap). Landscape: ring on the left, exercise block and controls on the right (the existing landscape layout) | Fin `xmark`, outline `list.bullet`, sound `speaker.wave.2` |
| **Bilan** (§7.4) | One column; effort pills wrap | Portrait: one column, 680 pt. Landscape: circuits on the left, "Ressenti global", notes and the buttons on the right | Enregistrer `checkmark` |
| **Historique** (§7.5) | `WeekStrip` at full width, cards stacked | Portrait: the same, `LogCard`s in two columns. Landscape: the week and its list on the left, the selected log on the right | `plus` (Ajouter une séance faite) |
| **Recettes, Guides** lists (§7.7) | List | Portrait: list. Landscape: list and overview side by side | Nothing |
| **Recipe or guide overview** (§7.7) | Checklist card, then the steps | Portrait: checklist on the left, steps on the right. Landscape: the detail pane, stacked | Commencer `play.fill` |
| **Cooking stepper** (§7.7) | Step text in title2, "Précédent" and "Suivant" at the bottom of the content | Portrait: the same with a larger image. Landscape: the step on the left, the image, the timer and the "Ingrédients" checklist on the right | Fermer `xmark`, Ingrédients `checklist` |
| **Minuteurs** (§7.8) | Sheet with one row per timer | Trailing sheet | Fermer `xmark`, `plus` (Nouveau minuteur) |
| **Now bar** (§7.9) | Stays the system's tab view accessory: it goes wherever the system places accessories beside a vertical tab bar | Above the horizontal tab bar, as on any iPhone | Decided by the system (§19.6) |
| **Journal alimentaire** day (§7.10) | Totals card with the gauges stacked, add row, meal cards | Portrait: the two gauges side by side, meal cards in two columns. Landscape: the day on the left, "Jours précédents" on the right | `calendar`, Photo du repas `camera.fill` |
| **Photo viewer** (§7.10) | Full screen, always dark | The same, larger | Fermer `xmark` |
| **Tâches de l’assistant** (§7.11) | List | The same; landscape: list and task side by side | Nothing |
| **Savoir** (§7.12) | The map under the bars, the fiche as a sheet with its peek, medium and large detents | Portrait: the same, the fiche as a trailing sheet. Landscape: `AdaptivePanes` with the map (or Liste) on the left and the fiche on the right, "Groupes" when nothing is selected. "Plein écran" covers both panes with the map, the fiche as a sheet over it (§7.12.3) | Filters `line.3.horizontal.decrease`, Carte or Liste toggle |
| **Recherche** (§8) | Field, `ScopePicker` chips under it, grouped results | Portrait: the same. Landscape: results on the left, the opened result on the right | Nothing (search is the tab itself) |
| **Onboarding** (§9.1) | Three steps, one column; the QR scanner fills the content | Content centred in a 480 pt column | Nothing |
| **Réglages** (§9.3) | Sheet with an inset grouped list, sections pushed | Portrait: the same sheet. Landscape: sections on the left, the section's content on the right | Fermer `xmark` |
| **Banners, undo toast, dialogs** (§3.2, §4.4, §10) | Banner under the title, toast above the bottom edge of the content, dialogs as the system presents them | The same, at the content width | Nothing |

Widgets, Live Activities, notifications and controls (§11) are drawn by the system on
whichever display is in use and need no Duo layout.

**v1 deviations, accepted on 2026-11-28.** In two-pane landscape the shell puts a section's
list in the list pane and its item in the detail pane. Savoir's detail pane shows "Groupes",
or the fiche of the selected node, beside the map, as above. Two screens differ from the
table for v1:

- **Journal alimentaire**: the day stays one column in the list pane, "Jours précédents"
  under it, and the detail pane reads "Rien de sélectionné". The day's own side-by-side
  layout shows only on the Mac and wherever the day gets the full width.
- **Réglages**: a sheet over both panes, sections pushed as on the folded phone.

Both wait for a shell that gives a list the whole width when nothing is open beside it.

### 19.5 Continuity when folding in the middle of a task

Folding or unfolding is a size change, never a restart. What must hold:

- **Where Sam is.** The selected tab and each tab's path live in the router. A
  pushed detail becomes the detail pane and back (§19.3). A presented sheet or cover
  stays presented.
- **Where he was reading.** Lists, transcripts and handoff bodies keep their scroll
  position by item id (`scrollPosition(id:)`), not by offset, because the row heights
  change with the width.
- **What he was typing.** A form's draft is held by its view model for as long as the
  sheet is presented; the focused field stays focused and the keyboard stays up. The
  reply composer of a handoff and the search field keep their text.
- **What is running.** The workout clock, the kitchen timers and the cooking step
  belong to `WorkoutEngine` and `TimerEngine`: a pose change redraws the runner and
  touches nothing else. No cue is replayed, no countdown restarts, and the effort bar
  keeps its remaining time.
- **What is pending.** An undo toast keeps counting and its write is still sent or
  cancelled; an upload keeps its progress ring; a photo just taken stays in the meal
  sheet.
- **Savoir.** The camera pose, the selection, the filters and the fiche's scroll
  position are kept; the sheet becomes the pane and back.
- **Nothing reloads.** No `.task` or `.id` is keyed on a size, a size class or
  `toolbarVerticalEdge`, since that would drop the state above and refetch.

The quality pass (A23) folds and unfolds in the middle of five tasks and checks each
point: a reminder form half filled, a running workout during a rest with the effort
bar up, a transcript scrolled to its middle, a meal sheet with a photo, a PR detail
opened from the list.

### 19.6 To check on the device

The simulator cannot be unfolded from the command line, so these wait for Sam's Duo:

1. The open inner display: which bars the system stands up, on which edge, and whether
   the horizontal size class is regular there (the stand-in window reports compact).
2. The half-folded pose: that `AdaptivePanes` splits on the hinge, and that no control
   of the runner or the stepper lands in the hinge region.
3. Where the Now bar goes when the tab bar is vertical. If the system drops the
   accessory there, the "En cours" row of Aujourd'hui and the Live Activity already
   carry the same content and nothing is added.
4. Rotation of the cover display.
5. Large titles unfolded in portrait. In the stand-in (626 × 890 pt), a tab root drawn as
   the primary of `ArrangementView` showed a small inline title over an empty band,
   while the same screen in a plain `NavigationStack` at the same size kept its large
   title (checked on 2026-11-28; the split probe and the path bindings were ruled out).
   Folded and landscape keep the large title. Check whether the real inner display does
   the same before working around it.
