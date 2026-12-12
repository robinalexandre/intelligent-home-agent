# Projects

| | |
|---|---|
| **What it does** | Plan any long task in Lineup: holidays, a route, hotels, activities, a move. You tell the assistant what you want; it drafts dated steps, you validate them, and each validated step becomes a reminder. When a step comes up, the assistant helps with it (options, comparisons, a checklist). Your long-term goals ([goals.md](goals.md)) show in the same list as measured projects. The assistant never books or pays for anything: a booking or a payment is a step you do yourself. |
| **What you need** | The hub for the Lineup app ([hub.md](hub.md)): `HUB_ENABLED=true` and `PUBLIC_URL`. A notes repository ([tasks.md](tasks.md)) for the reminders: without one you can draft and read plans, but a step cannot become a reminder. |
| **Settings** | `PROJECTS_ENABLED=true`, `PROJECTS_DIR`. All of them: [settings.md](settings.md#projects). |
| **Check it works** | In the chat, "plan a week in Lisbon in May": the assistant asks what it needs and drafts steps without making any reminder. In Lineup, open Projects, check the steps and validate: each shows in Reminders at its date. |
| **Verified** | The test suite only, against a simulated notes repository and a simulated app. |

The plans live on the server (`DATA_DIR/projects`, or `PROJECTS_DIR`, in `projects.json`);
Lineup reads them through the Hub API ([hub-api.md](hub-api.md#33-projects)).

## Kinds

- **Measured**: a goal, as in [goals.md](goals.md). It is still stored as a goal, so an older
  app keeps showing it under Activity; the Projects list shows it as a project of kind
  `measured` and the goal routes keep working. It needs `GOALS_ENABLED`.
- **Plan**: a title, short notes and dated steps. A step has a day (and optionally an hour),
  a title and details. It is a `draft` until you validate it, then `validated` (a reminder
  exists), then `done`.

## What the assistant does

- `draft_project` writes or changes a draft. Nothing reaches your reminders until you
  validate, in the app or by saying yes in the chat (`validate_project_steps` waits for your
  go like every write). Changing a plan replaces its drafts; validated steps stay.
- The go is bound to what you were shown. In the chat, the confirmation lists each step with
  its date, title and details, in full, with the plan's title, notes and space, and a link to the plan in Lineup. If a
  step, or the plan's title, notes or space (which go into every reminder), was edited or
  added after that, the go is refused and the assistant asks again. In
  Lineup, the plan page lists each draft in full, lets you tick the ones to validate, and
  sends the digest of what it displayed: a step changed since is refused the same way.
- `get_projects` lists the plans and, in `due`, the validated steps whose day has come: the
  assistant says so and helps with that step. `finish_project_step` marks it done when you
  say it is; the reminder stays yours to close in Reminders.
- It never books, buys or pays, and never says it did.

## Reminders

A validated step is written as a reminder in the notes repository, the same note the
Reminders screen writes: the step's title, its day, its details and the plan's notes, grouped
under the plan's title. A plan may be marked Pro or Perso, which the reminders follow.
