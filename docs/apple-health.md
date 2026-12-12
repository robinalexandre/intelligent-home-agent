# Apple Health

| | |
|---|---|
| **What it does** | The Lineup app on an iPhone or iPad reads what the user allows from Apple Health (steps, workouts, sleep, heart rate, resting heart rate, heart rate variability, weight, active energy) and sends it to this server, in the background. The assistant uses it in every answer and report that helps: the health tools, the goals, the Sunday review, the day's meal advice. |
| **What you need** | The hub for the Lineup app ([hub.md](hub.md)): `HUB_ENABLED=true`. An iPhone or iPad with the Lineup app; Health is not on the Mac or the web. |
| **Settings** | `APPLE_HEALTH_ENABLED=true`. All of them: [settings.md](settings.md#apple-health). |
| **Check it works** | In the Lineup app, Settings > Health, tick Steps: a first upload runs, and `GET /hub/v1/health` lists `steps` under `held`. In the chat, "how many steps today?". |
| **Verified** | The test suite only, against a simulated app. The app's HealthKit side was not run on a device from this repository. |

## What stays where

- **Only on this server.** The app sends the samples to the server it is paired with and to
  nothing else: not to Lineup's relay, not to iCloud, not to a model provider for training.
  They are read from the server's own database when the assistant answers, like any other
  data of yours.
- **Opt-in, type by type, on the phone.** The app asks iOS for each type separately, and
  sends only the types ticked in its Health settings. Untick a type, or leave Health, and the
  app asks the server to forget what it sent for it (`DELETE /hub/v1/health`).
- **Kept in `HUB_DIR/apple-health.sqlite`** (mode 600, next to the hub's other databases and
  in its backup). Only figures are kept: no device name, no source app, no location, no
  clinical records. No value is written to the log or the journal.
- **Nothing to configure for the phone.** A server that sets `APPLE_HEALTH_ENABLED` tells
  the app so in `GET /about`; an app that does not find `apple_health` there shows no Health
  settings. An older app works with this server, and this app works with an older server.

## How it merges with Withings

Both can be connected at once ([health.md](health.md)). Nothing is counted twice:

| Data | Rule |
|---|---|
| Steps, active energy | Per day, the larger figure stays, never the sum: Health Mate imports Apple Health's steps, so both count the same walk. The app sends hourly totals as HealthKit counts them across the iPhone and the watch. |
| Workouts | One session when two records overlap over half of the shorter one; Withings' sport and figures stay, Apple Health fills what is missing (calories, heart rate, distance). |
| Weight | An Apple Health weight within 30 minutes and 0.3 kg of a Withings weigh-in is that weigh-in (Health Mate writes to Apple Health); another one is a weigh-in of its own. |
| Sleep | One night per day: a Withings tracker's night wins, Apple Health's fills the days it has none. Overlapping stages from two devices are counted once. |
| Heart rate, resting heart rate, HRV | Apple Health only, under names of their own (`heart_rate_avg_bpm`, `resting_heart_rate_bpm`, `hrv_ms`), never mixed with a Withings spot reading. |

Without Withings, the same tools (`get_daily_activity`, `get_sleep`, `get_health_measures`,
`get_body_measurements`, `get_workouts`) answer from Apple Health alone; their description
says which sources they read. The goals ([goals.md](goals.md)) measure steps and weight against
both, and the food journal's advice for a day ([meals.md](meals.md)) is told that day's steps
and workouts when Apple Health holds them. A scheduled report such as a Sunday review gets
all of it by using these tools, with no change to the task.

What Apple Health sends is as old as the app's last upload: the app delivers new samples in
the background when iOS wakes it, which can be hours late. The tools say so in their notes.

## The API

[hub-api.md §32](hub-api.md#32-apple-health): `GET /health`, `POST /health/samples`,
`POST /health/deleted`, `DELETE /health`. Samples are keyed by HealthKit's own UUID, so an
upload sent twice, or from two devices, changes nothing.
