# Goals and activity

| | |
|---|---|
| **What it does** | You set a few long-term goals (sport sessions, steps a day, active minutes, days with meals noted, a weight or body fat to reach), each over a week, a month or a year. The Activity view shows this week at a glance (sessions, steps and active minutes per day) with a progress ring per goal; the assistant mentions a goal in the briefing only when it is meaningfully behind or just reached. |
| **What you need** | The hub for the Lineup app ([hub.md](hub.md)): `HUB_ENABLED=true` and `PUBLIC_URL`. Data to measure against: sport sessions ([guides.md](guides.md) logs or [health.md](health.md)), Withings for steps, active minutes and body measures, the food journal ([meals.md](meals.md)) for meal days. |
| **Settings** | `GOALS_ENABLED=true`, `GOALS_DIR`. All of them: [settings.md](settings.md#goals-and-activity). |
| **Check it works** | In Lineup, open Activity (Perso), add "3 sport sessions a week": the ring fills as sessions are logged. In the chat, "what are my goals?" lists them with where each stands. |
| **Verified** | The test suite only, against simulated sources and a simulated app. |

The goals live on the server (`DATA_DIR/goals`, or `GOALS_DIR`, in `goals.json`) and Lineup
shows them through the Hub API ([hub-api.md](hub-api.md#30-goals-and-activity)). Progress
is computed when asked from what the server already reads; nothing new is connected.

## Goals

| Metric | Counts | Needs |
|---|---|---|
| `sessions` | sport sessions in the period, a session seen by several sources counted once | a logged session (Lineup, the chat) or Withings |
| `steps` | the daily average of the days with data | Withings |
| `active_minutes` | the larger of the watch's active minutes and the sessions' minutes, per day, summed | Withings or sessions |
| `meal_days` | days with at least one meal noted | the food journal |
| `weight_kg`, `fat_percent` | a target to reach, from the latest reading when the goal was set; no period | Withings |

A week runs from Monday, a month and a year are calendar ones. A goal whose source is not
set up is `unknown`: it shows no ring and the assistant never says it is behind. A weight or
body-fat goal exists only if you set it.

Statuses: `done` (the target is reached), `on_track`, `behind` (a count under 60% of the
pace once 40% of the period has gone; a daily average under 70% of the target) and
`unknown`.

## Turning it on

Goals are opt-in, in Features. A server that already holds sport data gets it on once, and
only once: when Withings is connected, or a session was logged in the last 30 days.
Otherwise it stays off until you turn it on. `GOALS_ENABLED=true` in `.env` turns it on
for good; a choice made in the app is never overridden. Off, the routes answer `404` and
the app hides the view.

## What the assistant does with it

- `get_goals` reads the goals with their progress, and with `week` the days of this week.
  Its `to_mention` lists the goals worth saying unasked: one that is behind, or just
  reached. The briefing says one short line about those, never when none is, never about a
  goal that is `unknown`, and never about a weight or body-fat goal that is not reached.
- `set_goal` and `delete_goal` write only when you ask, and wait for your go like the other
  writes: the code shows the goal in words first; a deletion also needs a message of
  yours.
