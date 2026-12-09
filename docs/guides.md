# Guides: workouts, recipes and step-by-step guides

| | |
|---|---|
| **What it does** | The assistant writes workout programmes, recipes and other step-by-step guides that you follow in the Lineup app, with timers; you log your workout sessions there (or tell them in the chat), and it reads them back to make the next ones progress. |
| **What you need** | The hub for the Lineup app ([hub.md](hub.md)): `HUB_ENABLED=true` and `PUBLIC_URL`. |
| **Settings** | `GUIDES_ENABLED=true`, `GUIDES_DIR`. All of them: [settings.md](settings.md#guides). |
| **Check it works** | Ask "write me a 20-minute bodyweight circuit for three days a week": the assistant answers with a link that opens it in Lineup. Then "I did session A this morning at 7, all rounds": it is in Lineup's Sport. |
| **Verified** | The test suite only, against a simulated app. Ported from a private deployment where the guides, the sessions and the Lineup screens are used daily. |

The guides live on the server (`DATA_DIR/guides`, or `GUIDES_DIR`) and Lineup shows them:
the native app on the iPhone and the Mac, the web app at `<PUBLIC_URL>/lineup/` elsewhere,
both through the Hub API ([hub-api.md](hub-api.md#9-guides-workouts-meals)). Timers run on
each device; the server keeps none.

## Kinds of guides

- **Workout**: sessions > circuits > exercises, with rounds, rests in seconds, and for
  each exercise reps or a duration, a load, cues and a picture.
- **Recipe**: servings, ingredients ticked off as you go, then the steps one at a time; a
  step that waits on a clock has a timer, and several run at once for batch cooking.
- **Guide**: any other step-by-step guide, shaped like a recipe.

Recipes and guides can be edited in the app; a guide deleted there waits 30 days in a
trash, where the assistant can bring it back. Pictures are images kept on the server: a
drawing of the assistant's, a photo from the free exercise bank
(`EXERCISE_PHOTOS_ENABLED`), a photo you sent. Never a web address: the app shows nothing
from elsewhere.

## Workout history

A session's day and time are the phone's own when it sends them (its zone, day and time),
else read from its start in `TIMEZONE`. Sessions are logged by the app's player, added
afterwards in the app, or noted by the assistant from the chat. For each exercise the app
may ask, round by round, how hard it felt (RPE 1 to 10) with a short note.

## Planned sessions

Sport lists the days and times you plan to train, such as every Tuesday at 14:00 and every
Friday at 7:30, in the phone's time zone. Lineup's Today offers the next session of your
programme only around one of them: from two hours before until the end of that day, or
until a session is logged for it (a morning session leaves an evening one still to do).
With nothing planned, Today never offers it: you start the session from Sport whenever you
like. An older server keeps offering it every day, as before.

## What the assistant does with it

- `save_guide` creates or replaces a guide from structured data, and answers with its link
  in Lineup. After a request that read a web page, an email or a file you sent, saving
  waits for your go: what it keeps shows in the app and comes back to the assistant later.
- `list_guides` and `get_guide` find a guide and read it whole to change it;
  `restore_guide` brings back one deleted in the app.
- `get_guide_history` reads the sessions logged (rounds, reps and loads done, the effort
  felt round by round, the feeling, the notes) before it writes or adjusts a programme:
  an easy round calls for more load or reps, a very hard one for less, a note of pain for
  lightening or swapping the exercise.
- `add_workout_session` notes a session you told about in the chat: the programme and
  session, the day, the start time, how long, the rounds done of each circuit you name,
  and reps, loads, efforts, feeling and notes only as you said them. A session of the same
  programme already there within two hours is not added again. Its link opens the session
  in Lineup, where you add how it felt.
- `get_workouts` counts these sessions with the other sports of the week, a session the
  watch recorded too given once ([health.md](health.md#workouts)).

## Data

`guides.json`, `logs.json` (the latest 2,000 sessions), `schedule.json` (the planned
sessions), `trash.json` and `images/`, in `GUIDES_DIR`. Nothing leaves the server; the images are served only to paired devices.
