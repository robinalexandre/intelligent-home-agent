# Health: weigh-ins, activity, sleep, workouts and other measures from Withings

| | |
|---|---|
| **What it does** | Answers "what do I weigh?", "how many steps today?", "how did I sleep?", "what sport did I do this week?" and how it changed, from Withings devices. Read-only. |
| **What you need** | A Withings account with a scale, a watch, a sleep mat or a blood pressure monitor, and a free application on developer.withings.com. |
| **Settings** | `WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET`, `WITHINGS_REFRESH_TOKEN`, written by `scripts/withings_login.py`; `WITHINGS_LOGIN_LINK` (off) for a login link from the phone. The wizard's `health` item names the script and offers the link when the agent has a public address. |
| **Check it works** | `get_body_measurements`, `get_daily_activity` and `get_workouts` are in the startup log's tools (`withings_login` too with the link on); ask "what do I weigh?" or "what sport did I do this week?". |
| **Verified** | Not run against the real service from this repository yet: the test suite only, against simulated services. |

With a Withings account connected, the agent can answer "what do I weigh?", "how much did I
lose this month?", "how many steps did I walk this week?" or "how did I sleep last night?".
It only reads; it never writes to Withings.

`get_body_measurements` gives:

- the latest weigh-in, with what the scale measured: weight, fat percent and mass, lean
  and muscle mass, water, bone mass, visceral fat index, heart rate (which of these you
  get depends on the scale);
- how each changed over the last 7 and 30 days;
- every weigh-in of the period asked for (30 days by default, up to a year).

A weigh-in the scale could not tell apart from another person's is left out.

Three more tools read what the other devices measure, only what they measure (a type no
device took is left out, never an error):

- `get_daily_activity`: today so far (steps, distance, floors, active calories, and until
  when the watch synced), the period's totals, the daily averages over the last 7 and 30
  complete days, the steps' trend, and each past day. When two devices count the same walk,
  the larger count is kept, never the sum.
- `get_sleep`: last night (bedtime, wake time, time asleep, time to fall asleep, wakeups,
  light, deep and REM sleep, score, heart and breathing rate, snoring and apnea when
  measured), and the averages over 7 and 30 days. Only nights a Withings watch or sleep mat
  recorded come through Withings' API: nights Health Mate imports from Apple Health don't.
- `get_health_measures`: heart rate, blood pressure, SpO2, temperature, VO2max, ECG
  intervals, atrial fibrillation results and vascular age, each with its latest reading,
  its averages over 7 and 30 days and its range; plus the ECG recordings. A result is
  given as Withings states it, never as a diagnosis.

Activity, sleep and workouts need the `user.activity` access. A login made before these
tools existed only has `user.metrics`: the tools then say so, and redoing the login
(`scripts/withings_login.py`, or the [link from the phone](#reconnect-from-the-phone))
adds it.

Apple Health, from the Lineup app on an iPhone or iPad, feeds the same tools
([apple-health.md](apple-health.md)): with both connected, nothing is counted twice, and
with no Withings account the tools answer from Apple Health alone.

Other brands are not read. A service that offers an MCP server can be added as a
[connector](connectors.md) instead.

## Workouts

`get_workouts` gives the sport sessions of the week (or of the last N days, up to 90):
totals by day and by sport (sessions, minutes, distance, calories, and top speed and jumps
when a source measures them), then each session with its day, start, sport, length and
the figures known. It reads every source set up and merges them into one list:

- **Withings**: the workouts in Health Mate, those it imports from another app (Apple
  Health, for instance) included, with their calories, average heart rate and distance.
  Health Mate's own sport names are used: a sport it has no category for comes through
  as a near one, or as `other`.
- **The guides' sessions**, with `GUIDES_ENABLED`: the sessions of a workout programme
  timed or logged in Lineup or told in the chat ([guides.md](guides.md)), as `workout`
  with the programme's name.

A session two sources hold (a programme followed in Lineup while the watch recorded it)
is given once, when they overlap over half of the shorter one: the first source's sport
and figures stay (Withings first), the other fills what is missing (the programme's
name). A workout Health Mate holds twice, its own and an imported copy, counts once too.
When one source can't be read, the others still answer and the reply says which one is
missing. Without any source, the tool isn't there.

Another source (a sport app with an API) is a class with a `name`, a `description` and
`async sessions(since, until)` returning `Workout`s (`tools/workouts.py`), added to the
list `main.build_registry` gives `build_workout_tools`.

## Connect it

1. On [developer.withings.com](https://developer.withings.com), sign in with your Withings
   account and create an application (*Public API integration*). Its callback URL is the
   one the script prints, `http://localhost:8585` unless you pass `--port`.
2. On a computer with a browser:

   ```bash
   python scripts/withings_login.py
   ```

   Give it the application's client id and secret, sign in on the page it opens and
   accept reading your measures and activity. It checks that the weigh-ins can be read and writes
   `WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET` and `WITHINGS_REFRESH_TOKEN` to
   `withings-credentials.env`.
3. Add those three lines to the `.env` the agent reads, restart the agent, and delete the
   file.

Withings renews the refresh token each time it is used. The agent keeps the current one
in `DATA_DIR/withings.json` (the data volume with Docker), so the value in `.env` is only
the first one: if that file is lost, run the script again (or use the link below). Don't
use the same token from two places.

To disconnect, remove the three settings, and revoke the access in the Withings app
(Settings > Partner apps).

## Reconnect from the phone

When the login must be redone (the refresh token was lost, or it lacks an access), the
agent can send a link instead of you running the script on a computer:

1. Give the agent a public https address (`PUBLIC_URL`, [setup step 4](setup.md)).
2. In your application on developer.withings.com, add
   `<PUBLIC_URL>/v1/withings/callback` to its callback URLs, next to the script's one.
3. Set `WITHINGS_LOGIN_LINK=true` and restart the agent.

Ask "connect Withings again" (or the agent offers it when a tool says the login must be
redone): `withings_login` gives a link to Withings' own login page. Sign in and accept;
Withings brings you back to the agent, which takes the new token and keeps it in
`DATA_DIR/withings.json`. Each link works once, for 10 minutes, and only from a
conversation, never from a scheduled task. The page answers anyone who opens it, but
only a link's own state, used once, lets a code in; the access log keeps the path, not
the code. A new `WITHINGS_REFRESH_TOKEN` written in `.env` later takes over from the one
the link brought.

## Privacy

- Weigh-ins, activity, sleep, workouts and the other measures are said only when you ask. The agent is told never to bring them up on its
  own, nor in the morning briefing or the evening recap, and to give a few rounded figures
  and the trend rather than the whole list. This is an instruction to the model, not a
  rule the code can enforce: on a shared speaker, think about who hears the answer.
- They are your own data, not public: after reading them, a web search in the same
  request waits for your go, so no query can carry them out.
- They go to the language model you chose, like everything the agent reads. With a hosted
  model that means the provider's servers; a local model keeps them at home.
- With the journal on (`JOURNAL_KEEP_DAYS`), the reply to such a question is kept in
  `DATA_DIR/journal` like any other reply.
