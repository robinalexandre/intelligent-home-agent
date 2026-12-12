/**
 * Every URL path of the web app, in one table, mirroring the native app's deep links
 * (`apple/App/Shared/Navigation/DeepLink.swift`, DESIGN §3.6):
 *
 *     hub://<kind>/<rest>?<query>   <->   https://<host>/lineup/<kind>/<rest>?<query>
 *
 * A link the assistant sends opens the native app where it is installed (Universal Links) and this
 * web app anywhere else, so a deep link's path here must never change. Screens with no deep
 * link (the lists, Recherche, Réglages) get a path of their own that never collides with a
 * deep link kind. `links.test.ts` checks this table against DeepLink.swift and the router.
 */

/** The path the app is served under (vite.config.ts `base`, the server's `/lineup/`). */
export const BASE_PATH = '/lineup';

/**
 * The deep link kinds of DeepLink.swift, with their path patterns (relative to BASE_PATH,
 * react-router syntax). `pair` carries `?host=&code=`, `meals` `?new=photo|text`, `session`
 * `?m=<message index>`.
 */
export const DEEP_LINKS = {
  today: 'today',
  timers: 'timers',
  meals: 'meals/:day?',
  workout: 'workout/:guideId/:session',
  pr: 'pr/:id',
  review: 'review/:id',
  run: 'run/:id',
  /** A GitHub deployment waiting for a review (the `deploy.waiting` push links here). */
  deployment: 'deployment/:id',
  issue: 'issue/:id',
  reminder: 'reminder/:id',
  handoff: 'handoff/:id',
  session: 'session/:id',
  guide: 'guide/:id',
  /** A logged session, opened in its log form (`add_workout_session` links here). */
  log: 'log/:id',
  note: 'note/:id',
  pair: 'pair',
  /** What the assistant learned about the user (docs/hub-api.md §21). */
  portrait: 'portrait',
  /** What the assistant thought about at night (§22). */
  dreams: 'dreams',
  /** The chat with the assistant (the `chat.reply` and `chat.proposal` pushes link here). */
  chat: 'chat',
  /**
   * The link the hub writes under a reply asking for a login: the fill dialog over the chat,
   * for the tab the assistant opened the login on (docs/browser.md).
   */
  fill: 'fill',
  /** Lieux: the places the phone watches and their tasks (§15). */
  places: 'places',
  /** Mails: what the assistant does to the user's emails by itself (§25). */
  mails: 'mails',
  /** Veilles: searches and prices followed across sites (§26), and one watch. */
  watches: 'watches',
  watch: 'watch/:id',
  /**
   * Followed repositories (§29): `repos`, `repos/add?provider=&sign_in=1` (the add sheet), or
   * `repos/<account>?q=` (an account's repositories, searched). Opens Réglages › the screen.
   */
  repos: 'repos/:id?',
  /** Goals and this week's activity (§30). */
  activity: 'activity',
  /** One plan and its steps (§33); `hub://project/<id>?space=`. */
  project: 'project/:id',
} as const;

export type DeepLinkKind = keyof typeof DEEP_LINKS;

/** Screens with no deep link: lists and the app's own pages. */
export const PAGES = {
  pullRequests: 'pr',
  reviews: 'review',
  pipelines: 'run',
  issues: 'issue',
  reminders: 'reminder',
  handoffs: 'handoff',
  sessions: 'session',
  /** What a run from the app may do in a session (docs/hub-api.md §8.4, "The rights a run has"). */
  sessionRights: 'session/:id/rights',
  sport: 'sport',
  /** Projects of a space (§33). */
  projects: 'projects',
  recipes: 'recipes',
  guides: 'guides',
  tasks: 'tasks',
  knowledge: 'note',
  search: 'search',
  chat: 'chat',
  /** The assistant's card, opened from the chat's title. */
  assistantCard: 'assistant',
  settings: 'settings',
  followUps: 'settings/followups',
  sentinel: 'settings/sentinel',
  approvals: 'settings/approvals',
  /** Sending emails: which mailboxes may send after the user's tap, and the sends. */
  mailSend: 'settings/mail-send',
  accounts: 'settings/accounts',
  features: 'settings/features',
  /** Which computers take messages and new sessions from the app (§8.4). */
  sessionsSettings: 'settings/sessions',
  /** Where a service sends the browser back after a connector's sign-in (docs/hub-api.md §2.10). */
  connectorsCallback: 'connectors/callback',
  /** Which repositories the dev activity follows, on which accounts (docs/hub-api.md §29). */
  followedRepos: 'settings/repos',
  /** Portrait's long lists in full: what is remembered, the guesses checked. */
  portraitFacts: 'portrait/facts',
  portraitGuesses: 'portrait/guesses',
} as const;

const enc = encodeURIComponent;

function withQuery(path: string, query: Record<string, string | number | null | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== null && value !== undefined && value !== '') params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `${path}?${text}` : path;
}

/**
 * Path builders, relative to the router's basename (what `<Link to>` takes). Use these, never
 * a hand-written string, so a link always matches the table above.
 */
export const paths = {
  today: () => '/today',
  timers: () => '/timers',
  meals: (day?: string | null, capture?: 'photo' | 'text') =>
    withQuery(day ? `/meals/${enc(day)}` : '/meals', { new: capture }),
  workout: (guideId: string, session: number) => `/workout/${enc(guideId)}/${session}`,
  pr: (id: string) => `/pr/${enc(id)}`,
  review: (id: string) => `/review/${enc(id)}`,
  run: (id: string) => `/run/${enc(id)}`,
  deployment: (id: string) => `/deployment/${enc(id)}`,
  issue: (id: string) => `/issue/${enc(id)}`,
  reminder: (id: string) => `/reminder/${enc(id)}`,
  handoff: (id: string) => `/handoff/${enc(id)}`,
  session: (id: string, message?: number | null) => withQuery(`/session/${enc(id)}`, { m: message }),
  /** `cooking` opens a recipe's or a guide's stepper at its saved step (web only). */
  guide: (id: string, cooking = false) => withQuery(`/guide/${enc(id)}`, { cook: cooking ? 1 : null }),
  log: (id: string) => `/log/${enc(id)}`,
  note: (id: string) => `/note/${enc(id)}`,
  pair: () => '/pair',
  portrait: () => '/portrait',
  dreams: () => '/dreams',
  places: () => '/places',
  repos: (account?: string | null, q?: string | null) => withQuery(account ? `/repos/${enc(account)}` : '/repos', { q }),

  pullRequests: () => '/pr',
  reviews: () => '/review',
  pipelines: () => '/run',
  issues: () => '/issue',
  reminders: (space: 'pro' | 'perso') => withQuery('/reminder', { space }),
  handoffs: () => '/handoff',
  sessions: () => '/session',
  sessionRights: (id: string) => `/session/${enc(id)}/rights`,
  sport: (day?: string | null) => withQuery('/sport', { day }),
  recipes: () => '/recipes',
  activity: () => '/activity',
  projects: (space: 'pro' | 'perso') => withQuery('/projects', { space }),
  project: (id: string) => `/project/${enc(id)}`,
  guides: () => '/guides',
  tasks: () => '/tasks',
  mails: () => '/mails',
  watches: () => '/watches',
  watch: (id: string) => `/watch/${enc(id)}`,
  knowledge: () => '/note',
  search: () => '/search',
  chat: () => '/chat',
  fill: () => '/fill',
  assistantCard: () => '/assistant',
  settings: () => '/settings',
  followUps: () => '/settings/followups',
  sentinel: () => '/settings/sentinel',
  approvals: () => '/settings/approvals',
  mailSend: () => '/settings/mail-send',
  accounts: () => '/settings/accounts',
  features: () => '/settings/features',
  sessionsSettings: () => '/settings/sessions',
  connectorsCallback: () => '/connectors/callback',
  followedRepos: () => '/settings/repos',
  portraitFacts: () => '/portrait/facts',
  portraitGuesses: () => '/portrait/guesses',
} as const;

/**
 * The web path of a `hub://` link, relative to the router's basename, or null for a link
 * this table does not know. `hub://pr/x` -> `/pr/x`; the query is kept as it is.
 */
export function webPathOf(link: string): string | null {
  const match = /^hub:\/\/([a-z]+)(\/[^?#]*)?(\?[^#]*)?$/i.exec(link.trim());
  if (!match) return null;
  const kind = match[1]!.toLowerCase();
  if (!(kind in DEEP_LINKS)) return null;
  return `/${kind}${match[2] ?? ''}${match[3] ?? ''}`;
}

/** The absolute URL of a `hub://` link on this server: `https://<host>/lineup/pr/x`. */
export function webUrlOf(link: string, origin: string): string | null {
  const path = webPathOf(link);
  return path === null ? null : `${origin}${BASE_PATH}${path}`;
}
