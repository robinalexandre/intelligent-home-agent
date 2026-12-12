/**
 * The sidebar's entries (DESIGN §3.3, the native `Place`): where each leads, the space it
 * belongs to, and its "needs you" count from the overview (never a total; nothing pending
 * shows no number).
 */

import type { Feature } from '../api/about';
import type { AttentionItem, Overview } from '../api/overview';
import type { Scope, Space } from '../api/types';
import { paths } from '../app/links';
import type { IconName } from '../design/Icon';
import { offers } from '../shared/assistant';
import { inScope } from '../shared/scope';
import { shellCopy } from './copy';

export type PlaceId = keyof typeof shellCopy.place;

export interface Place {
  id: PlaceId;
  title: string;
  icon: IconName;
  /** Domain colours tint symbols only (DESIGN §12.1); Pro places keep the tint. */
  color: string;
  to: string;
  space: Space | null;
  /** The part of the server it needs (`GET /about`); none: always there. */
  feature?: Feature;
  /** A place that several parts of the server feed (Sport and activity): shown when any is offered. */
  anyOf?: Feature[];
  /** Whether the current location belongs to this place. */
  matches: (pathname: string, search: URLSearchParams, state: unknown) => boolean;
  count?: (overview: Overview, scope: Scope) => number;
}

const under = (...prefixes: string[]) => (pathname: string) =>
  prefixes.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));

function stateSpace(state: unknown): Space | null {
  const space = (state as { space?: unknown } | null)?.space;
  return space === 'pro' || space === 'perso' ? space : null;
}

const attention = (kind: string, space?: Space) => (overview: Overview, scope: Scope) =>
  inScope(overview.attention, scope).filter(
    (item: AttentionItem) => item.kind === kind && (space === undefined || item.space === space),
  ).length;

/** `/guide/<id>` is a programme, a recipe or a guide: the screen puts its place in the state. */
const guideOf = (place: 'sport' | 'recipes' | 'guides') => (pathname: string, _search: URLSearchParams, state: unknown) =>
  under('/guide')(pathname) && ((state as { place?: unknown } | null)?.place ?? 'recipes') === place;

const remindersOf = (space: Space) => (pathname: string, search: URLSearchParams, state: unknown) =>
  under('/reminder')(pathname) && (search.get('space') ?? stateSpace(state)) === space;

/** `/projects?space=` lists a space's projects; `/project/<id>` belongs to the space the list was opened from. */
const projectsOf = (space: Space) => (pathname: string, search: URLSearchParams, state: unknown) =>
  under('/projects', '/project')(pathname) && (search.get('space') ?? stateSpace(state) ?? 'perso') === space;

export const TODAY: Place = {
  id: 'today',
  get title() {
    return shellCopy.place.today;
  },
  icon: 'today',
  color: 'var(--tint)',
  to: paths.today(),
  space: null,
  matches: (pathname) => pathname === '/' || under('/today')(pathname),
  count: (overview, scope) => inScope(overview.attention, scope).length,
};

export const CHAT: Place = {
  id: 'chat',
  feature: 'chat',
  get title() {
    return shellCopy.place.chat;
  },
  icon: 'chat',
  color: 'var(--assistant-text)',
  to: paths.chat(),
  space: null,
  // The assistant's card belongs with the chat its title opens it from.
  matches: under('/chat', '/assistant'),
};

export const KNOWLEDGE: Place = {
  id: 'knowledge',
  feature: 'knowledge',
  get title() {
    return shellCopy.place.knowledge;
  },
  icon: 'knowledge',
  color: 'var(--tint)',
  to: paths.knowledge(),
  space: null,
  matches: under('/note'),
};

export const PORTRAIT: Place = {
  id: 'portrait',
  feature: 'portrait',
  get title() {
    return shellCopy.place.portrait;
  },
  icon: 'portrait',
  color: 'var(--assistant-text)',
  to: paths.portrait(),
  space: null,
  matches: under('/portrait'),
};

export const DREAMS: Place = {
  id: 'dreams',
  feature: 'dreams',
  get title() {
    return shellCopy.place.dreams;
  },
  icon: 'moon',
  color: 'var(--assistant-text)',
  to: paths.dreams(),
  space: null,
  matches: under('/dreams'),
};

/** The places the phone watches and their tasks (the Mac sidebar's Lieux). */
export const PLACES: Place = {
  id: 'places',
  feature: 'location',
  get title() {
    return shellCopy.place.places;
  },
  icon: 'places',
  color: 'var(--tint)',
  to: paths.places(),
  space: null,
  matches: under('/places'),
};

export const PRO_PLACES: Place[] = [
  {
    id: 'pullRequests',
    feature: 'dev',
    get title() {
      return shellCopy.place.pullRequests;
    },
    icon: 'pullRequests',
    color: 'var(--tint)',
    to: paths.pullRequests(),
    space: 'pro',
    matches: under('/pr'),
    count: attention('pr'),
  },
  {
    id: 'reviews',
    feature: 'dev',
    get title() {
      return shellCopy.place.reviews;
    },
    icon: 'reviews',
    color: 'var(--tint)',
    to: paths.reviews(),
    space: 'pro',
    matches: under('/review'),
    count: attention('review'),
  },
  {
    id: 'pipelines',
    feature: 'dev',
    get title() {
      return shellCopy.place.pipelines;
    },
    icon: 'pipelines',
    color: 'var(--tint)',
    to: paths.pipelines(),
    space: 'pro',
    matches: under('/run'),
    count: attention('build'),
  },
  {
    id: 'issues',
    feature: 'dev',
    get title() {
      return shellCopy.place.issues;
    },
    icon: 'issues',
    color: 'var(--tint)',
    to: paths.issues(),
    space: 'pro',
    matches: under('/issue'),
  },
  {
    id: 'proReminders',
    feature: 'reminders',
    get title() {
      return shellCopy.place.proReminders;
    },
    icon: 'reminders',
    color: 'var(--domain-reminders)',
    to: paths.reminders('pro'),
    space: 'pro',
    matches: remindersOf('pro'),
    count: attention('reminder', 'pro'),
  },
  {
    id: 'handoffs',
    feature: 'handoffs',
    get title() {
      return shellCopy.place.handoffs;
    },
    icon: 'handoffs',
    color: 'var(--domain-handoffs)',
    to: paths.handoffs(),
    space: 'pro',
    matches: under('/handoff'),
    count: attention('handoff'),
  },
  {
    id: 'sessions',
    feature: 'sessions',
    get title() {
      return shellCopy.place.sessions;
    },
    icon: 'sessions',
    color: 'var(--tint)',
    to: paths.sessions(),
    space: 'pro',
    matches: under('/session'),
  },
  {
    id: 'proProjects',
    feature: 'projects',
    get title() {
      return shellCopy.place.proProjects;
    },
    icon: 'projects',
    color: 'var(--tint)',
    to: paths.projects('pro'),
    space: 'pro',
    matches: projectsOf('pro'),
  },
];

export const PERSO_PLACES: Place[] = [
  {
    id: 'sport',
    anyOf: ['guides', 'goals'],
    get title() {
      return shellCopy.place.sport;
    },
    icon: 'sport',
    color: 'var(--domain-sport)',
    // The sessions first; a server with goals only (no guides) opens the week's activity.
    get to() {
      return offers('guides') ? paths.sport() : paths.activity();
    },
    space: 'perso',
    matches: (pathname, search, state) => under('/sport', '/workout', '/log', '/activity')(pathname) || guideOf('sport')(pathname, search, state),
  },
  {
    id: 'meals',
    feature: 'meals',
    get title() {
      return shellCopy.place.meals;
    },
    icon: 'meals',
    color: 'var(--domain-meals)',
    to: paths.meals(),
    space: 'perso',
    matches: under('/meals'),
  },
  {
    id: 'persoProjects',
    feature: 'projects',
    get title() {
      return shellCopy.place.persoProjects;
    },
    icon: 'projects',
    color: 'var(--tint)',
    to: paths.projects('perso'),
    space: 'perso',
    matches: projectsOf('perso'),
  },
  {
    id: 'recipes',
    feature: 'guides',
    get title() {
      return shellCopy.place.recipes;
    },
    icon: 'recipes',
    color: 'var(--domain-recipes)',
    to: paths.recipes(),
    space: 'perso',
    matches: (pathname, search, state) => under('/recipes')(pathname) || guideOf('recipes')(pathname, search, state),
  },
  {
    id: 'guides',
    feature: 'guides',
    get title() {
      return shellCopy.place.guides;
    },
    icon: 'guides',
    color: 'var(--domain-guides)',
    to: paths.guides(),
    space: 'perso',
    matches: (pathname, search, state) => under('/guides')(pathname) || guideOf('guides')(pathname, search, state),
  },
  {
    id: 'persoReminders',
    feature: 'reminders',
    get title() {
      return shellCopy.place.persoReminders;
    },
    icon: 'reminders',
    color: 'var(--domain-reminders)',
    to: paths.reminders('perso'),
    space: 'perso',
    matches: remindersOf('perso'),
    count: attention('reminder', 'perso'),
  },
  {
    id: 'tasks',
    feature: 'tasks',
    get title() {
      return shellCopy.place.tasks;
    },
    icon: 'tasks',
    color: 'var(--assistant-text)',
    to: paths.tasks(),
    space: 'perso',
    matches: under('/tasks'),
  },
  {
    id: 'mails',
    feature: 'mail_automations',
    get title() {
      return shellCopy.place.mails;
    },
    icon: 'envelopeOpen',
    color: 'var(--tint)',
    to: paths.mails(),
    space: 'perso',
    matches: under('/mails'),
  },
  {
    id: 'watches',
    feature: 'watches',
    get title() {
      return shellCopy.place.watches;
    },
    icon: 'tag',
    color: 'var(--tint)',
    to: paths.watches(),
    space: 'perso',
    matches: under('/watches', '/watch'),
  },
];

export const SEARCH: Place = {
  id: 'search',
  get title() {
    return shellCopy.place.search;
  },
  icon: 'search',
  color: 'var(--tint)',
  to: paths.search(),
  space: null,
  matches: under('/search'),
};

export const SETTINGS: Place = {
  id: 'settings',
  get title() {
    return shellCopy.place.settings;
  },
  icon: 'settings',
  color: 'var(--label-secondary)',
  to: paths.settings(),
  space: null,
  matches: under('/settings'),
};

export const TIMERS: Place = {
  id: 'timers',
  get title() {
    return shellCopy.place.timers;
  },
  icon: 'timers',
  color: 'var(--timer-alarm)',
  to: paths.timers(),
  space: null,
  matches: under('/timers'),
};

export const ALL_PLACES: Place[] = [TODAY, CHAT, KNOWLEDGE, PORTRAIT, DREAMS, PLACES, ...PRO_PLACES, ...PERSO_PLACES, SEARCH, SETTINGS, TIMERS];

/** Whether the server offers what the place shows. */
export function offered(place: Place): boolean {
  if (place.anyOf) return place.anyOf.some(offers);
  return place.feature === undefined || offers(place.feature);
}

export function currentPlace(pathname: string, search: URLSearchParams, state: unknown): Place | undefined {
  return ALL_PLACES.find((place) => place.matches(pathname, search, state));
}
