# Lineup on the web

| | |
|---|---|
| **What it does** | Lineup, the hub's app, as an installable web app (PWA) at `https://<your domain>/lineup/`: today's overview, reminders, handoffs, pull requests and runs, sessions, the knowledge map, programmes, recipes, meals, long-term goals and this week's activity, timers, the assistant's tasks, what it does to your mail by itself and your watches (searches and prices followed across sites), in Pro and Perso spaces. |
| **What you need** | The hub API on the same server (`/hub/v1`), the agent reachable over HTTPS (step 4 of [setup.md](setup.md)), and a paired device. The Docker image builds the app itself. |
| **Settings** | `LINEUP_WEB_DIR` (the build folder, already right in the image). |
| **Check it works** | Open `https://<your domain>/lineup/`: the pairing screen shows. Without a build, `/lineup/` answers 404. |
| **Verified** | The app's own test suite (Vitest, against a mocked hub) and its build. Not run yet against this repository's hub API: it was written against the hub's contract. |

## How it is served

The image builds `web/lineup` in a Node stage (`npm ci`, `npm run build`) and copies only
its `dist/` into the agent's image, where `lineup_web.py` serves it at `/lineup/`:

- hashed assets are cached for a year; `index.html`, the service worker and the manifest
  are fetched again on every start, so a deploy reaches an installed app at its next start;
- a path that is not a file of the build is a route of the app (`/lineup/pr/<id>`) and gets
  `index.html`; a missing asset stays a 404;
- every answer carries a strict Content-Security-Policy (`script-src 'self'`, no inline
  script, no third party), `X-Frame-Options: DENY` and `noindex`.

The app talks only to `/hub/v1` on the same origin, so it needs no CORS. The device token
is kept in the browser's `localStorage` for that origin; "Déconnecter" revokes the device
on the server and erases the token and every copy of the data.

Right after pairing, the app offers to make this browser's passkey, the lock on « Mes
positions » in Lieux: the only moment one can be made, and it needs the app opened at a
domain name, not an IP address ([location.md](location.md#your-positions-in-a-browser)).

To work on the app itself, see [web/lineup/README.md](../web/lineup/README.md).

## What the app asks the server

The hub API is described in `docs/hub-api.md`. Beyond it, the app reads one small route:

`GET /hub/v1/about` (an `app` token):

```json
{
  "assistant_name": "Sam",
  "languages": ["en", "fr"],
  "features": ["dev", "reminders", "handoffs", "sessions", "knowledge", "tasks", "guides", "meals", "requests", "followups", "sentinel", "autonomy", "chat"]
}
```

- `assistant_name` is the `ASSISTANT_NAME` setting. Every sentence of the app that names
  the assistant uses it ("Sam's tasks", "Ask Sam"; "Tâches de Sam", "Demander à Sam"). The
  app keeps the last answer on the device; before the first one it says "Assistant".
- `languages`: the languages the server speaks, its own first (the `LANGUAGE` setting the
  setup writes). The app speaks the first one, French, English, Spanish or Simplified Chinese (see
  [Language](#language)).
- `features`: the parts of the hub this server offers. Each hides a part of the app when
  absent: `dev` (pull requests, review requests, pipelines, issues), `reminders`,
  `handoffs`, `sessions`, `knowledge`, `tasks` (the assistant's tasks), `guides`
  (programmes, recipes, guides), `meals`, `goals` (Activity: goals and this week at a glance, reached from the Sport and activity line), `projects` (plans of dated steps, in Perso and Pro), `watches` (Veilles), `requests` (« Envoyer à… », « Demander à… »),
  `jobs` (a handoff sent to a coding job), `followups`, `sentinel` and `autonomy` (the
  three screens of Réglages), `chat` (Discussion), and `main_channels` (Réglages ›
  Discussion principale: the chats where the assistant writes by itself and asks its
  questions, `GET`/`PUT /main-channels`, shown only with two chats set up at least). Without
  the field, every part shows. A feature the user
  turned off in Réglages › Fonctionnalités is not listed either
  ([hub-api.md](hub-api.md#25-optional-features)): its sidebar places, Aujourd’hui rows,
  palette verbs and search results go, and a link to one of its screens says it is off,
  with a button to turn it on again when the hub allows it. A space with no place left
  (Pro without `dev`, `reminders`, `handoffs` and `sessions`, say) leaves
  the sidebar and the Tout | Pro | Perso picker, and a scope remembered on it falls back
  on Tout.
- A server without the route answers `404`: the app keeps "Assistant" and shows every
  part.

The app uses these names on the wire, with no assistant's name in them:

| What | Path or field |
|---|---|
| A request to the assistant (§9.5) | `POST /assistant/requests`, `GET /assistant/requests/{id}` |
| A handoff sent to the assistant as a coding job (§6.2) | `POST /handoffs/{id}/assistant`, the field `assistant_job` |
| A meal estimated by the assistant (§9.2) | `"by": "assistant"` |
| The assistant's own notes in the knowledge map (§14) | `"root": "assistant"` |

Azure DevOps pull requests (`host: "ado"`, the `ado` source) show only when the server
sends them: Azure DevOps is read by a computer that has access to it, never by the server.

## Language

The app speaks French, English, Spanish and Simplified Chinese, every screen in all four:

1. the language picked on the device, in Réglages › Cet appareil › Langue (Settings › This
   device › Language), kept in this browser only;
2. otherwise the hub's own language, the first of `languages` in `GET /about`, so a hub set
   up in English shows English everywhere;
3. before the hub has answered (the pairing screen) or when it speaks none of them, the
   browser's language, English when it is none of them.

Dates, times, numbers and lists follow the language and the browser's region ("26 Nov",
"7:30 PM" in `en-US`, "19:30" in `en-GB`). The labels of Réglages › Fonctionnalités and
Discussion principale are asked in the same language (`GET /features?lang=`,
`GET /main-channels?lang=`). What the hub and the user wrote
(reminders, notes, sessions, recipes, the assistant's replies) shows as it was written.

## Discussion

`/lineup/chat` is the chat with the assistant ([hub-api.md §20](hub-api.md#20-chat)), the
thread the iPhone and the Mac share. The reply arrives over the event stream, read with
`fetch` so the token stays in a header; when the stream cannot be had twice in a row, the
app polls every few seconds and says so. Files go by the paperclip, a paste or a drop (a
photo by the camera button on a phone); the microphone records on a tap (Envoyer or the
bin), or while held and sent on release, with a timer and a waveform; a refused micro, a
browser that cannot record or a hub without transcription each get their sentence. What
waits for the user's go is a card: one checkbox per action, ticked by default unless the
request read a page that spoke to an assistant (then nothing is ticked, the warning is red,
and Tout accepter asks a second click). Entrée sends, Maj + Entrée breaks the line, Échap
stops the assistant, Ctrl Entrée in a card accepts the selection, `/` goes to the
composer. A `hub://chat` link has no path here yet: the native app's deep links do not
list it.

## Not in this version

- Languages other than these four: the app falls back to English. The install manifest
  (the app's description and its two shortcuts) is French only.
- The Apple app's deep links (`hub://…`) open the same paths here; the check that both
  list the same kinds runs only where the Apple app's sources sit next to this one.
