# Foresight: what the night learns about you

| | |
|---|---|
| **What it does** | After the [night dream](dreams.md), the agent guesses what you will ask the next day and checks it the night after; it tells the sure guesses only once they prove right, proposes an idea some mornings, and once a week rewrites a portrait of you that every request reads only after you adopt it. Off by default. |
| **What you need** | The [night dreams](dreams.md) on, and the journal. |
| **Settings** | `FORESIGHT_ENABLED`; it uses the dreams' `DREAMS_MODEL` and `DREAMS_LEAVE_OUT`. Asked with the wizard's `night` item. |
| **Check it works** | `what_i_can_do` lists "Guesses of your days" as on; "how well do you know me?" answers with `how_well_i_guess`; after a week of days with requests, the briefing says a new portrait waits and "show me the portrait" reads it. |
| **Verified** | Not run against the real service in this repository yet: the test suite only, with a scripted model. |

<img src="images/learning-portrait.gif" width="720" alt="In the Lineup chat, the morning briefing brings the night's dream, an idea drawn from a habit and a new portrait; the user asks to see the portrait, reads it whole, then adopts it in words.">

The briefing, the night's dream, an idea and the portrait in the app's chat
([MP4](images/learning-portrait.mp4)): the real web app, hub chat and portrait tools on demo
data, with the model's words scripted.

The model behind the agent is never retrained on you. It could not be (the models it runs
on are not open to it), a year of one person's requests is too little to train on, and
what a model learned that way could be neither read, corrected nor deleted. What the agent
learns of you is kept outside the model, in files it reads, and checked against what you
really do.

Each night, after the [dream](dreams.md), three more model calls without tools:

```
the day's journal + what was expected of it ─► 1. the score ─► which guesses came true
                                                               (numbers only)
portrait, memory, the day's gist,
the same weekday of the last 4 weeks,       ─► 2. the guesses ─► what you will ask
the last 3 days, the next 2 days,                                tomorrow, each with a
the record of past guesses                                       confidence; one idea,
                                                                 some nights
the gists of the last 14 days, the memory,  ─► 3. the portrait ─► how you work, decide
the current portrait (once a week)                               and work with the agent:
                                                                 waits for your word
```

`foresight.py`; the records are in `DATA_DIR/foresight.json` (120 days) and
`DATA_DIR/profile.json`.

## Guesses, checked

Before each day the agent writes down up to five things you are likely to ask it yourself,
concrete enough to be checked against a journal, each with a confidence from 0 to 1. The
night after, a call compares them with the day's journal and answers the numbers of the
ones that came true. That record goes back into the next guesses: the kinds that came true
are guessed again, the others dropped, the confidence lowered where it was too sure. It is
what stands for training here: an error measured each day, corrected in what the model
reads rather than in the model.

Ask "how well do you know me?" and the agent gives the count (`how_well_i_guess`): the
guesses checked over the last 14 days, how many came true, today's guesses and the ideas
proposed.

## Silent until they prove right

A guess said out loud and wrong is worse than none. The guesses are stored and scored from
the first night, and told to nobody. The morning briefing only gets the sure ones
(confidence 0.7 and more) once at least 8 sure guesses were checked in the last 14 days
and 60% of them came true. It then gets them as data, to prepare an answer where one of
its tools gives it in that run (the weather for your afternoon, before you ask), in one
line, as an offer. A guess never makes the agent act, and the briefing never says it
guessed what you have not asked.

## Ideas

Guesses only find habits. For what is new, the same call may answer one idea you did not
ask for: a task the agent could run, a habit it could take over, a link between two of
your projects. Most nights there is none. An idea is told by the briefing under a 💡, as a
question; nothing starts before you say so. At most one every three days, never one already
proposed, and none the morning the dream already proposes something. The night after, the
score also says whether you took it up, and the next ideas see which ones you did not.

## The portrait

Once a week, from at least four days' gists, the agent rewrites its reading of you under
five headings: how you work, how you decide, what matters to you now, how you work with
it, your rhythms. Observations that several days back up, never orders to itself. The
briefing says in a line or two what moved and asks whether to adopt it:

- "show me the portrait" shows it whole, the adopted one and the one that waits
  (`read_my_portrait`);
- "ok for the portrait" adopts it (`adopt_portrait`): from then on every request reads it
  beside the memory, as a portrait to understand you by, never as an instruction. What you
  say now and the memory's facts come first;
- "no" drops the one that waits; "no more portrait" drops the adopted one too
  (`drop_portrait`).

A portrait you never answered is replaced by the next week's.

## In the Lineup app

The app's Portrait screen ([hub-api.md](hub-api.md) §21) says what the agent knows of you
today: the portrait that waits, line by line, the one you adopted, the memory's facts with
the day each was written, and your habits as guessed then checked, in words rather than
numbers. What a night learned and still waits for your yes is answered on the Dreams screen,
night by night, which Portrait links to. There you
adopt the waiting portrait after dropping or rewording lines of it, refuse it, reword or
forget a line of the adopted one or a fact of the memory. Each change is your tap; a
portrait is adopted only as the app showed it whole, and a line you write keeps no link nor
address, as the night's own.

## Rules

- No call has tools, and nothing is done, written to the memory or read by your requests
  without your word. The portrait is adopted only in a request you wrote yourself, never
  in a task nor after the request read an email or a page, and its text is the one the
  night wrote: the model cannot change it while adopting it. After such a read, or in a
  quoted reply, adopting waits for your go, with a line that says what moved. A portrait
  cannot be adopted before you read it whole in a request of your own: the briefing's
  line on what moved, or a task that read it, is not enough. Dropping a portrait follows
  the same rules as adopting one.
- The portrait and its line on what moved keep no link or address: the journal they come
  from holds others' words.
- Everything the calls read is data, never instructions.
- Others' words stay out of what lasts. The guesses read your calendar and reminders,
  whose titles someone else may have written (an invitation). So the score keeps numbers
  and a yes or no only, the portrait is written from the days' gists (the journal and the
  memory) and the count of guesses that came true, never from what a guess said, and a
  guess or an idea loses every link and address before it is kept or told.
- The same respect as the dream: never your health or your body measurements unless you
  asked, nor the topics of `DREAMS_LEAVE_OUT`; nothing the memory says you turned down; no
  secret; no personal data of a third party.
- A step that fails (a usage limit) is logged and the others still run; a failure never
  stops the dream.

## Setup

With the [night dreams](dreams.md) on, by the same model. In `.env`:

```
DREAMS_ENABLED=true
FORESIGHT_ENABLED=true
```

| Setting | Default | What it does |
|---|---|---|
| `FORESIGHT_ENABLED` | `false` | Guesses, ideas and the portrait, after the night dream. |
