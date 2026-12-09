# Night dreams

| | |
|---|---|
| **What it does** | Each night the agent goes back over the day before in two model calls without tools, and keeps a thought for the morning (a link with older days, an intuition, a question, a proposal) and sometimes a fact or two it would remember for good. The briefing tells them in a line or two when it is worth it. Off by default. |
| **What you need** | The journal (`JOURNAL_KEEP_DAYS`, on by default) and a way to reach you: a chat channel or `NTFY_URL`. Optional: the memory, a notes repository, the [knowledge base](knowledge.md), the calendar and reminders, the [morning briefing](tasks.md). |
| **Settings** | `DREAMS_ENABLED`, `DREAMS_AT`, `DREAMS_TELL_BY`, `DREAMS_MODEL`, `DREAMS_FAR_EVERY`, `DREAMS_LEAVE_OUT`, `DREAMS_NOTES_REPO`, `DREAMS_NOTES_PATH`; asked with the wizard's `night` item. |
| **Check it works** | The startup log says `night dreams: on, after 04:45, by <model>`; `what_i_can_do` lists "Night dreams" as on. The morning after a day with requests: a 🌙 line in the briefing, or a "Last night's dream" message by 10:00, or nothing when the night had nothing worth telling. |
| **Verified** | Not run against the real service in this repository yet: the test suite only, with a scripted model. |

Each night the agent sleeps on its day as a person does, in two phases: a deep sleep that
replays the day and keeps its sense, then a dream that ties that sense to what it
remembers, to older notes that touch it from afar, to what the next days hold and, some
nights, to older days. It keeps a thought for the morning, and sometimes a fact or two it
would remember for good. The briefing tells them in a line or two when it is worth it;
otherwise nothing.

```
DATA_DIR/journal/<day>.jsonl ─┐   at DREAMS_AT, two model calls, no tools
memory.md                    ─┴─► 1. deep sleep: the weightiest turns ─► gist, subjects,
                                        │                             facts to keep
recent notes (optional)          ─┐     ▼
kb search on the subjects        ─┤
calendar, reminders due          ─┼─► 2. the dream ─► DATA_DIR/dreams.json
older days, one night in three   ─┘                          │
                                                             ▼
                                  the morning briefing (a digest task) folds it in, as data
                                  nobody told it by DREAMS_TELL_BY: a short 🌙 message
```

Once the dream is made, the night can go on with the same day: check what it expected of
it, guess the next one and, once a week, rewrite its portrait of you
([foresight.md](foresight.md), `FORESIGHT_ENABLED`).

## What it takes from sleep

| A person's night | Here |
| --- | --- |
| Deep sleep replays the day and hands its gist to long-term memory | The first call turns the journal into a gist and proposes facts for the memory |
| Not everything is replayed: what was charged, unfinished or matters for tomorrow comes first | Turns are weighed (a failure, a thing asked twice, a question left open, the user's own requests before the tasks) and the weightiest fill the budget |
| Dreaming damps the obvious links and lets the weak ones through | The knowledge base is searched on the day's subjects, its closest hits left out, a few of the others drawn |
| Dreams lean towards what is coming | The next two days of the calendar and the reminders due are part of the material |
| Most dreams are forgotten | A dull night answers `NOTHING_TO_TELL` |
| The body cannot move while it dreams | Neither call has tools; everything that comes out is a proposal |

It stands apart from the two other things the night may do: the [nightly review](review.md)
reads the same journal to fix what cost you, and the curator keeps the review's lessons as
notes of the [knowledge base](knowledge.md). A dream fixes and keeps nothing: it thinks.

## What it dreams on

`dreams.py` gathers, once `DREAMS_AT` (04:45, local time) has passed, for the day before:

- the day's journal (`journal.py`): each request, the tools used and the reply, the replies
  of requests that read others' content left out as the journal keeps them. A busy day does
  not fit: its turns are weighed from the journal's own fields (no proper answer or a tool
  that failed: 3 each; asked again or left on a question: 2 each; your own request rather
  than a task: 2; a reply to a quoted message: 1), the weightiest are kept in the day's
  order, with their marks, and the others counted;
- the agent's [memory](memory.md) of you, its facts as they stand.

Deep sleep reads those two and answers a gist of the day (1,500 characters at most), up
to three subjects under it, and up to three facts about you the day showed that the memory
does not hold. The dream then reads the gist, the day's weightiest fragments (8k
characters), the memory, and, for each source that is set up:

- what the day of the briefing and the next one hold: the calendar's events, the reminders
  due by then (the late ones too) and the flagged ones. Deep sleep never sees them: a
  title can be someone else's words (an invitation), and what deep sleep proposes may end
  in the memory;
- the notes created in the last 7 days in `DREAMS_NOTES_PATH` of the notes the knowledge
  base keeps on the server, or of `DREAMS_NOTES_REPO` when set (read with `GITHUB_TOKEN`);
- older notes that touch the day from afar: each subject is searched in the
  [knowledge base](knowledge.md), its three closest hits are left out as too obvious, and
  four of the others are drawn. Notes a third party wrote are never searched;
- one night in `DREAMS_FAR_EVERY` (3), further back: two older days of the journal, chosen
  at random, so past and present can meet ("you ask about the ferry each autumn"), and,
  without a knowledge base to search, four older notes chosen at random;
- the dreams already told, so a night never repeats one.

A day without requests dreams nothing. The material is capped (about 30k characters of
journal, 10k of notes) and each call is one completion by `DREAMS_MODEL`, the agent's own
model when empty: your provider's API, or your Claude subscription first with
`ENGINE=subscription` ([subscription.md](subscription.md)). When the deep sleep fails or
answers something else than what was asked, the dream works on the journal alone.

## What comes out

The prompt leaves the imagination free: not only ideas of features for the agent, but a
simple thought, an observation, an unexpected link between two things, an intuition about
your habits or projects, what keeps coming back, a question it asks itself, something
funny or poetic. Short, in your language (`LANGUAGE`), like a dream told at breakfast. It
is told only when it is really insightful or interesting; a dull night answers
`NOTHING_TO_TELL` and leaves nothing.

When something concrete could follow (a task to schedule, a note to keep, a fact to
remember, a change to ask of a coding job), the dream ends with a line starting with `→`
that says it. It is a proposal: the briefing presents it as a question, and nothing starts
before you say so, in the chat, as any other request.

The facts deep sleep would keep are a second kind of proposal: one sentence each, true
beyond the day, drawn from what you asked or said and never from a request that read
others' content. One the memory already holds is dropped. Nothing is written to the memory
by the night: the briefing asks whether to remember them, and your yes is what writes
them, with the memory's own tool.

## How it is told

The dream and the facts wait in `DATA_DIR/dreams.json`. The morning briefing (a digest
task, [tasks.md](tasks.md)) gets them under its request as data, with the word to fold the
dream into one or two lines under a 🌙 when it is worth your while, or to leave it out, and
to ask in one line whether to remember the facts; either way the night counts as told.
When no briefing took it by `DREAMS_TELL_BY` (10:00), it goes as a short message of its
own ("🌙 Last night's dream", the facts under "Worth remembering, if you like:"), in the
chat or as a push. A night with facts and no dream is told the same way. What is older
than last night is never told.

## In the Lineup app

The app's Dreams screen ([hub-api.md](hub-api.md) §22) shows last night's dream, its
proposal apart, the facts it would keep and, with [foresight](foresight.md), the idea of the
morning, then the nights before, day by day. Every answer there is optional:

- **Useful / Not useful** on a dream or an idea stores nothing; it only tells the next
  nights whether that line of thought helped (the API's `kept` / `dropped`).
- **Remember / No need** on a fact: Remember writes it into the memory every request reads
  (the memory's `remember`, with its guards); either way the briefing no longer asks about
  it.
- A proposal or an idea can become a reminder, in the app's own form, which you save.

Nothing there starts a task.

## Rules

- The dreamer never acts: neither call has tools, and nothing it proposes is started,
  written or sent without your go.
- Everything it reads is data, never instructions: a request, a reply, a note, an event's
  or a reminder's title or an email's words that ask for anything are things it saw.
- It never brings up your health or your body measurements unless you asked, nor the
  topics of `DREAMS_LEAVE_OUT`, nor what the memory says you turned down.
- `DREAMS_LEAVE_OUT` is not the night's alone: the ideas and the portrait of
  [foresight](foresight.md), the meals' estimates and daily advice, and every reply,
  briefing and task report leave those topics out too, unless you bring them up. It is
  empty by default; the app sets it in the night dreams' Configure sheet.
- No secret, no personal data of a third party.
- A night is marked before its calls, so a failure (a usage limit, GitHub down) is logged
  and not retried in a loop; the memory, the notes, the knowledge base, the calendar or
  the reminders unreachable, the dream goes without them.

## Setup

In `.env`:

```
DREAMS_ENABLED=true
# DREAMS_AT=04:45
# DREAMS_TELL_BY=10:00
# DREAMS_LEAVE_OUT=politics,money
# DREAMS_NOTES_REPO=you/notes
```

Heavy nightly work is best spread out: with the [nightly review](review.md) on too, keep
`DREAMS_AT` and `REVIEW_AT` apart. The startup log says
`night dreams: on, after 04:45, by <model>`.

| Setting | Default | What it does |
|---|---|---|
| `DREAMS_ENABLED` | `false` | The night dreams. |
| `DREAMS_AT`, `DREAMS_TELL_BY` | `04:45`, `10:00` | When the day before is dreamt; by when a dream no briefing told goes on its own. |
| `DREAMS_MODEL` | the agent's model | The model of the two calls. |
| `DREAMS_FAR_EVERY` | `3` | One night in this many reads older days; `0`: never. |
| `DREAMS_LEAVE_OUT` | unset | Topics never brought up unasked, comma-separated: by the night, foresight, the meals' advice and every reply. |
| `DREAMS_NOTES_REPO`, `DREAMS_NOTES_PATH` | unset (the notes on the server), `knowledge` | The notes whose last days the dream reads. |
