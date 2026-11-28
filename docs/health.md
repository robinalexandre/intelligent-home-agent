# Health: Withings, and your workouts

| | |
|---|---|
| **What it does** | Answers "what do I weigh?", "how did I sleep?", "how many steps today?", "what sport did I do this week?" from your Withings account, and your Waterspeed sessions if you use that app. Read-only. |
| **What you need** | A Withings account (a scale, a watch, a sleep mat, or only Health Mate on your phone) and a free application on developer.withings.com; for Waterspeed, your own account in that app. |
| **Settings** | `WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET`, `WITHINGS_REFRESH_TOKEN`, written by `scripts/withings_login.py`; `PUBLIC_URL` for a login link from a phone; `WATERSPEED_REFRESH_TOKEN` (and optionally `WATERSPEED_API_KEY`), written by `scripts/waterspeed_login.py`. The wizard's `health` item names the scripts and asks for the Waterspeed token. |
| **Check it works** | `get_body_measurements`, `get_daily_activity`, `get_sleep`, `get_health_measures` and `get_workouts` are in the startup log's tools; ask "what do I weigh?" or "what sport did I do this week?". |
| **Verified** | Not run against the real services from this repository: the test suite only, against simulated services. Waterspeed's `getActivities` is not a documented public API. |

With Withings connected, the agent can answer "what do I weigh?", "how much did I lose
this month?", "how did I sleep last night?", "how many steps this week?", "what was my
blood pressure?" or "what sport did I do this week?". It only reads; it never writes to
Withings or Waterspeed.

| Tool | What it gives |
|---|---|
| `get_body_measurements` | The latest weigh-in (weight, fat, lean and muscle mass, water, bone mass, visceral fat, heart rate: what the scale measures), how each changed over 7 and 30 days, every weigh-in of the period. A weigh-in the scale could not tell apart from another person's is left out. |
| `get_daily_activity` | Today so far (steps, distance, floors, active calories, and until when the watch synced), the period's totals, the daily averages over the last 7 and 30 complete days, the steps' trend. Two devices counting the same walk count once. |
| `get_sleep` | Last night (bedtime, wake time, time asleep, time to fall asleep, wakeups, light, deep and REM sleep, score, heart and breathing rate, snoring and apnea when measured), the averages over 7 and 30 days, each night. |
| `get_health_measures` | The other measures your devices take: heart rate, blood pressure, SpO2, temperatures, VO2max, ECG intervals, atrial fibrillation results, vascular age, with the latest reading, the 7 and 30 days averages and the range; the ECG recordings. |
| `get_workouts` | Your sport sessions from every source (below), totals by day and by sport, then each session: sport, time, distance, top speed in km/h and knots, jumps, spot, calories, heart rate, when known. 7 days by default. |
| `withings_login` | With `PUBLIC_URL` only: a link to log in to Withings again from a phone. |

Only what your devices measure comes back: a type nothing measured is left out, never an
error. Today's activity is what the watch or Health Mate last synced.

**Sleep from another app.** Withings' API only shares the nights a Withings watch or the
Sleep Analyzer mat recorded. The nights Health Mate shows from Apple Health (an Apple
Watch, the iPhone) never come through it, unlike the steps and the workouts: `get_sleep`
says so, and those nights stay in the Health app.

## Connect Withings

1. On [developer.withings.com](https://developer.withings.com), sign in with your Withings
   account and create an application (*Public API integration*). Its callback URL is the
   one the script prints, `http://localhost:8585` unless you pass `--port`. If the agent
   has a public address (`PUBLIC_URL`), add `https://<that address>/v1/withings/callback`
   too.
2. On a computer with a browser:

   ```bash
   python scripts/withings_login.py
   ```

   Give it the application's client id and secret, sign in on the page it opens and
   accept reading your measures and your activity. It checks that the weigh-ins and the
   workouts can be read and writes `WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET` and
   `WITHINGS_REFRESH_TOKEN` to `withings-credentials.env`.
3. Add those three lines to the `.env` the agent reads, restart the agent, and delete the
   file.

The agent asks for two accesses: `user.metrics` (the measures and the ECGs) and
`user.activity` (the workouts, the daily activity and the sleep). A login made before the
agent read anything but the scale lacks the second one: the tools say so, and the login is
redone once.

**From a phone.** With `PUBLIC_URL` set and its callback URL added to the Withings
application, ask "reconnect Withings": the agent gives a link, valid 10 minutes and once.
Accept there, and Withings brings you back to the agent's own address
(`/v1/withings/callback`), which takes the new token and keeps it. Only a link the agent
just gave lets a login in; the access log never keeps the callback's code. A task can't
ask for such a link.

Withings renews the refresh token each time it is used. The agent keeps the current one
in `DATA_DIR/withings.json` (the data volume with Docker), so the value in `.env` is only
the first one: if that file is lost, log in again. A new token in `.env` (another login
from the script) takes over the kept one at the next start. Don't use the same token from
two places.

To disconnect, remove the three settings, and revoke the access in the Withings app
(Settings > Partner apps).

## Workouts

`get_workouts` merges every source set up. A session found in several (their times
overlap by half or more) is given once: the first source's sport and figures stay, the
others fill in what it lacks (the watch's calories and heart rate).

- **Withings Health Mate**: the workouts of a Withings watch, and those Health Mate imports
  from the phone's health app (an Apple Watch's, through Apple Health): turn workouts on
  in Health Mate's link with that app. It reads with the Withings connection above.
- **Waterspeed** (optional, read first): sessions of the Waterspeed water sports app, with
  their speed, jumps and spot. Withings has no wing foil category, so a wing session the
  watch recorded shows as surf there; matched with a Waterspeed session, it takes
  Waterspeed's sport.

Another source is a class with a `name`, a line for the description (`covers`) and
`async sessions(since, until)` (`WorkoutSource` in `tools/workouts.py`); other parts of
the agent read the merged sessions with `Workouts.sessions`.

### Waterspeed

The agent signs in as you with your account's refresh token and calls only the web app's
`getActivities` function, which answers with your own sessions. This is the function the
Waterspeed web app itself calls, not a documented public API: it may change without
notice. The web API key is read from the web app's public configuration unless
`WATERSPEED_API_KEY` is set.

From a computer: sign in at https://waterspeedapp.web.app, then run
`python scripts/waterspeed_login.py`; its first lines say what to paste in the browser's
console, and it writes `WATERSPEED_REFRESH_TOKEN` (and the key) to
`waterspeed-credentials.env`.

From a phone: sign in at https://waterspeedapp.web.app in the browser, then open a
bookmark whose address is the line below. It shows the token in a box to copy, and sends
nothing anywhere. Put it in `.env` as `WATERSPEED_REFRESH_TOKEN` and restart the agent.

```
javascript:(()=>{indexedDB.open('firebaseLocalStorageDb').onsuccess=(e)=>{e.target.result.transaction('firebaseLocalStorage').objectStore('firebaseLocalStorage').getAll().onsuccess=(r)=>{const u=r.target.result.map((x)=>x.value).find((v)=>v&&v.stsTokenManager);prompt(u?'WATERSPEED_REFRESH_TOKEN':'Not signed in',u?u.stsTokenManager.refreshToken:'')}}})()
```

The token gives access to your whole Waterspeed account, though the agent only reads your
sessions: keep it as secret as a password. Signing out everywhere in the app ends it.

## Privacy

- All of this is said only when you ask. The agent is told never to bring it up on its
  own, nor in the morning briefing or the evening recap, and to give a few rounded figures
  and the trend rather than the whole list. An ECG or atrial fibrillation result is given
  as Withings states it, never as a diagnosis. These are instructions to the model, not
  rules the code can enforce: on a shared speaker, think about who hears the answer.
- It is your own data, not public: after reading it, a web search in the same request
  waits for your go, so no query can carry it out.
- It goes to the language model you chose, like everything the agent reads. With a hosted
  model that means the provider's servers; a local model keeps it at home.
- With the journal on (`JOURNAL_KEEP_DAYS`), the reply to such a question is kept in
  `DATA_DIR/journal` like any other reply.
