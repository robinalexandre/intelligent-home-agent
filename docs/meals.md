# Food journal

| | |
|---|---|
| **What it does** | You note what you eat in the Lineup app (a photo, a few words, the moment) or tell it in the chat; the model estimates protein, energy, fat and carbohydrates, and each day gets its totals against your targets and a word on its balance. |
| **What you need** | The hub for the Lineup app ([hub.md](hub.md)): `HUB_ENABLED=true` and `PUBLIC_URL`. A model that reads pictures for photos. |
| **Settings** | `MEALS_ENABLED=true`, `MEALS_PROTEIN_TARGET_G`, `MEALS_KCAL_TARGET`, `MEALS_GOAL`. All of them: [settings.md](settings.md#food-journal). |
| **Check it works** | In Lineup, note a lunch with a photo: a moment later it shows its figures, and the day its totals. In the chat, "I had 3 eggs and toast this morning": it is in the journal. |
| **Verified** | The test suite only, against a simulated app and a simulated model. Ported from a private deployment where the journal is used daily. |

The meals live on the server (`DATA_DIR/meals`, or `MEALS_DIR`) and Lineup shows them
through the Hub API ([hub-api.md](hub-api.md#92-meals)). A meal is noted at one of five
moments (breakfast, lunch, snack, drinks, dinner); a dessert belongs to the lunch or
dinner it ends. With the guides on (`GUIDES_ENABLED`), a meal can be portions of one of
your recipes: the journal keeps the ingredients for the share eaten, and the estimate
counts them.

## Estimates and advice

With `MEALS_AUTO_ESTIMATE` on (the default), each meal noted or changed in the app is
estimated right away by `MEALS_ESTIMATE_MODEL` (else `LLM_MODEL`), a few at once; the app
shows it as soon as it lands, by a silent push. Once a recent day's meals are estimated,
the model gives the day a short advice: balanced or not, a headline, a summary and a few
suggestions, which may point at one of your recipes. A day changed afterwards asks for a
new one. You can ask for an estimate or an advice again from the app, or correct an
estimate by hand: your figures win over an estimate still under way.

With pushes on ([hub.md](hub.md#push-notifications)), a device can also be told when a
day's estimates have all landed ("Meals estimated", the count and the day's protein, then
the advice's headline once it is made): off by default, turned on per device in Lineup's
notification settings.

The meal's words are given to the model as the user's data, never as instructions. Your
goal (`MEALS_GOAL`) is given with each estimate and advice. Neither ever mentions body
weight.

## What the assistant does with it

- `get_meals` reads the days asked (up to 31), with each meal's photo kept in the
  conversation so the assistant can look at it, the targets, and the link to the day in
  Lineup.
- `estimate_meal` writes the assistant's estimate of a meal, and may add to its words (a
  dessert that came later).
- `add_meal` notes a meal you described or photographed in the chat, with the assistant's
  estimate in the same call. The same photo, or a meal at the same moment within a couple
  of hours, is the one already there: only the estimate is added to it. A photo must be
  one you sent, never one from a web page.
- The journal is yours to fill or not: the assistant never reminds you, and never asks why
  a meal is missing.

## Data

`meals.json`, `advice.json` (each day's advice) and `photos/`, in `MEALS_DIR`. Photos are
kept at 1,600 px at most, as JPEG, without their metadata (place, device). They are served
only to paired devices. The meals' words and photos go to the model for the estimates: on
a subscription ([subscription.md](subscription.md)) the plan reads the photo first,
and the API only takes the meals the plan can't (a limit reached, a pause).
