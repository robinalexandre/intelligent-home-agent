# Guides app: workouts, recipes and a food journal on the phone

| | |
|---|---|
| **What it does** | A small web app the agent serves itself, added to the phone's home screen: the workout programmes, recipes and step-by-step guides it writes, followed with timers; the sessions you log there, read back to adjust the next programme; optionally a food journal (a photo, a few words) whose meals it estimates, and the notes for your coding sessions. Off by default. |
| **What you need** | The agent reached over HTTPS from your phone (step 4 of [setup.md](setup.md#4-reaching-the-agent): Tailscale, Funnel, Cloudflare Tunnel, Caddy or Traefik). For the food journal's estimates, a model that reads pictures. |
| **Settings** | `GUIDES_ENABLED`, `GUIDES_URL`, `GUIDES_TOKEN`, the `MEALS_` settings, `GUIDES_NOTES_ENABLED`; the wizard's `guides` item. All of them: [below](#settings). |
| **Check it works** | `save_guide` is in the startup log's tools; ask "give me the link to the guides app", open it on the phone; ask for a 20-minute bodyweight workout and follow it. |
| **Verified** | Not run on a phone yet in this repository: the test suite (the store, the tools, every page and API call through the app, the page's logic and words under node), and the page opened in a headless Chrome against a test server. Ported from a version used daily on an iPhone (Safari, added to the home screen). |

The app is a few static files (`src/intelligent_home_agent/guides_static/`: no framework,
no build step) and an API, both served by the agent at its own address. Its words come
from the server in your `LANGUAGE` (English and French today, see
[Other languages](#other-languages)).

## Address and who can open it

The app lives at `https://<the agent's address>/guides/<token>/`. The token is a secret of
32 characters made once and kept in `DATA_DIR/guides/token`, unless `GUIDES_TOKEN` sets
one. It is the app's only key, like the address of a private calendar:

- any other address under `/guides/` answers 404, the same as an address that does not
  exist, the token being compared in constant time;
- the agent's own API (`/v1/...`) still wants `AGENT_API_TOKEN`: the app's token opens the
  app and nothing else;
- the pages load nothing from outside (a strict Content-Security-Policy), can't be framed,
  are never indexed and send no referrer, so the address does not leak from them;
- the access log writes `/guides/***/...` instead of the token;
- changing `GUIDES_TOKEN` (or deleting `DATA_DIR/guides/token`) changes the address and
  closes the old one; ask the agent for the new link.

How far the address reaches is the way you reach the agent (step 4 of setup.md):

| Way in | Who can open the app |
|---|---|
| Tailscale (`compose/tailscale.yml`) | your own devices on the tailnet, with the link: the best fit. |
| Tailscale Funnel, Cloudflare Tunnel, Caddy, Traefik | anyone on the internet who has the link. Keep it to yourself; change the token if it was shared. |
| This machine or the home network (plain HTTP) | the home network; the phone's browser then keeps no offline copy and the screen may sleep during a session (both need HTTPS). |

Nothing else needs opening: the app is served by the agent, behind the same proxy.
`GUIDES_URL` is that address as the phone sees it, for the links the agent sends:
`https://agent.example.com` with your own domain, `https://home-agent.<tailnet>.ts.net`
with Tailscale. Without it, `PUBLIC_URL`; without either, the agent sends the path and
says to open it at the agent's address.

## On the phone

1. Ask the agent for the link ("give me the link to the guides app"), open it in Safari
   (or Chrome on Android).
2. Share, then "Add to Home Screen". The app then opens full screen from its icon.

The home screen lists the categories: the food journal (with a camera button for a meal
in one tap), Workouts, Recipes and Guides (each once it has a guide; Workouts always, for
its history), and, when they are on, the reminders and handoffs of your coding sessions.

- **Workout**: pick a session, "Start the session". The clock sits in a ring that empties
  as the countdown runs, orange for work and mint for rest. Under it are the exercise,
  its reps, load, cues and picture, and the next exercise; then previous, pause and next.
  A bell, a spoken announcement (in your language) and a haptic tick mark each change,
  three short beeps come before the end of a countdown, and the session moves on by
  itself. The screen stays on (Wake Lock). An exercise of the programme opens on its own
  too, with its picture, without starting a session.
- **Effort after each exercise**: a sheet rises from the bottom: a 1 to 10 slider (RPE,
  coloured from green to red), quick notes ("Strain", "Pain"...) and a free note. The
  session goes on underneath. "Rate" keeps it, "Skip" or nothing keeps nothing.
- **End of session** (or ‹ to stop early): the report lists the rounds done, each
  exercise's reps and load prefilled from the plan, its efforts, the overall feeling and
  a note. A session left halfway resumes from its step for six hours.
- **Recipe or guide**: the ingredients are a checklist; "Start step by step" shows one
  step at a time. A step with a clock has a ⏱ button: its timers run side by side at the
  bottom of the screen, survive a reload or a locked screen, and ring until stopped.
- Sound and speech go through the 🔊 button. With an iPhone on silent, Safari plays no
  sound. iOS gives web apps no vibration API: the haptic ticks come from a hidden iOS
  switch, which Safari 18 answers with a tick when it follows a touch; Android vibrates.
- A locked phone suspends the page: a timer that ends then rings as soon as the app is
  back on screen. Keep the app open (the screen stays on) to hear it on time.
- Offline (a gym with no signal), the app and the guides last opened still work; a
  report is kept on the phone and sent when the network is back.

## Workout history

"Session history" (at the top of Workouts, or "History" on a programme) lists the
sessions done, latest first, by week or by day, with each one's programme, day and time,
length, rounds done, reps and loads, overall feeling, each exercise's effort round by
round, the notes, and whether it was added afterwards or by the agent. "Add a session
done" notes one done without the timer; tapping a session opens the same form to add or
change how it felt later, or to delete it. A session's day and time are yours
(`TIMEZONE`), whatever the phone sends.

## Food journal

With `MEALS_ENABLED=true`. The camera button opens the phone's own choice (take a photo or
pick one); the meal's sheet then opens with everything filled: the moment guessed from the
hour (breakfast, lunch, snack, dinner; drinks in one tap), the time, and an optional line
of text. "Save" is the only other tap. A dessert is no moment of its own: it goes with the
meal it ends.

"Food journal" shows a day (‹ › for the others), each meal with its photo, words and
estimate, and the day's totals: protein and energy as gauges against your targets when
you set them (`MEALS_PROTEIN_TARGET_G`, `MEALS_KCAL_TARGET`, low and high), fat and
carbohydrates. A meal can be changed or deleted.

Each meal noted or changed in the app is estimated at once in the background: one model
call with the photo and the words (`MEALS_ESTIMATE_MODEL`, else `LLM_MODEL`; on the Claude
subscription first when it is set up), told your goal if you gave one (`MEALS_GOAL`). The
model must read pictures for a photo; one that can't leaves the meal for the agent to
estimate in a chat ("look at my meals"). A new time or moment keeps the estimate; new words
or a new photo replace it. `MEALS_AUTO_ESTIMATE=false` turns it off. The photo and your
words are sent to the model provider, as with any message.

The phone sends the photo reduced (1,600 px); the server re-encodes it to a JPEG without
any of the camera's metadata (no GPS position, no device) before keeping it in
`DATA_DIR/guides/meals/photos/`, served only under the app's token. The agent never
reminds you to fill the journal.

## Notes for your coding sessions

With `GUIDES_NOTES_ENABLED=true` and a [notes repository](tasks.md#the-notes-repository) the
agent may write to (`GITHUB_TOKEN`, `NOTES_REPO`, `NOTES_WRITE=true`). "Reminders" lists the
open reminders (`ASSISTANT_REMINDERS_PATH`, not `past/`), due ones first: each opens as a
form (title, start, repeat, last day, group, details) to change, mark as done (a repeating
one: done for today, or stopped), or delete; "New reminder" writes one in the reminders
skill's format. "Handoffs" lists the open notes of `HANDOFFS_PATH`, to change or delete;
"New handoff" writes the skill's sections (goal, where it stands, next steps) with
`from: phone`, unsigned, so it never runs by itself. A note that runs by itself on a
computer (`run:`) is shown but never changed: a change would only stop it from running.

Everything goes through the GitHub API with the agent's token, encrypted where the
repository is (git-crypt), and a text that looks like a key or token is refused, as the
agent's own tools do. These notes are read by every coding session at its start: with
this on, the app's link is also a key to them. Keep it off unless the app is reachable
only by you (Tailscale).

## What the agent does with it

- `save_guide` creates or replaces a guide from structured JSON: a workout (sessions >
  circuits > exercises, with rounds and rests in seconds), a recipe or another guide
  (ingredients and steps, a timer on the steps that wait on a clock). Pictures are kept
  images (its drawings, the exercise photos, a photo you sent), copied for the app;
  nothing from the web.
- `list_guides` and `get_guide` find a guide and read it whole to change it.
- `get_guide_history` reads the logged sessions to adjust loads, reps and rounds in the
  next programme.
- `add_workout_session` notes a session you told about in the chat; one of the same
  programme within two hours that day is not added twice.
- `get_meals`, `estimate_meal` and `add_meal` read the journal (its photos as files the
  model looks at), write an estimate, and note a meal you described or photographed in
  the chat (once: the same meal is found again).

The writes (`save_guide`, `add_workout_session`, `add_meal`, `estimate_meal`) only touch
the app's own files; after a read of content written by others (a recipe on a web page, an
email) they wait for your go like any other write. Nothing in the app sends data out
except the food journal's estimate, to the model provider.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `GUIDES_ENABLED` | `false` | The app and its tools. |
| `GUIDES_URL` | `PUBLIC_URL` | The agent's address as the phone opens it, for the links. |
| `GUIDES_TOKEN` | made once, in `DATA_DIR/guides/token` | The secret in the app's address (24+ letters, digits, `-` or `_`). |
| `MEALS_ENABLED` | `false` | The food journal. |
| `MEALS_PROTEIN_TARGET_G`, `MEALS_KCAL_TARGET` | none | Daily targets, `[low, high]`. |
| `MEALS_GOAL` | none | Your goal in your words, for the estimates. |
| `MEALS_AUTO_ESTIMATE`, `MEALS_ESTIMATE_MODEL` | `true`, `LLM_MODEL` | Each meal estimated as soon as it is noted. |
| `GUIDES_NOTES_ENABLED` | `false` | The coding sessions' reminders and handoffs in the app. |

Data, in `DATA_DIR/guides/`: `token`, `guides.json`, `logs.json` (the latest 2,000
sessions), `images/`, and `meals/` (`meals.json` and `photos/`), each file mode 600.

## Other languages

The page holds no words: `src/intelligent_home_agent/guides_words.py` has them, English
and French, and the server sends those of `LANGUAGE`, English for any a language lacks.
To add one, copy the `EN` dictionary, translate it and add it to `LANGUAGES`; the test
suite checks every word the page uses is there. Dates and numbers follow the language
through the browser's own formats.

## Not done

- Workouts recorded by a watch or a scale (Withings, Apple Health) are not read into the
  history; the app's history is what you log in it or tell the agent.
- No push notifications from the app: a timer rings while the app is on screen.
