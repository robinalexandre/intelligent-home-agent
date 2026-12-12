/**
 * What this server is (`GET /about`, docs/lineup-web.md): the assistant's name, the
 * languages it speaks, and the parts of the hub it offers. A server without the route
 * answers `404`: the app then keeps its defaults and shows every feature. A feature the
 * user turned off (docs/hub-api.md §2.5) is not listed: every screen, row, card and verb of
 * it checks `offers()`. A demo or mock hub leaves `features` out to show everything.
 */

import type { HubClient } from './client';

/** The parts of the app that need a part of the server some servers leave out. */
export const FEATURES = [
  'dev',
  'reminders',
  'handoffs',
  'sessions',
  'knowledge',
  'tasks',
  'guides',
  'meals',
  'requests',
  'jobs',
  'followups',
  'sentinel',
  'autonomy',
  // The Mails screen (docs/hub-api.md §25): absent from a hub that predates it.
  'mail_automations',
  // Veilles (docs/hub-api.md §26): absent from a hub that predates it.
  'watches',
  // Sending a draft after the user's tap on that exact email, and its settings: absent before.
  'mail_send',
  'chat',
  'portrait',
  'dreams',
  'location',
  // Choosing the main chats in Réglages (`/main-channels`).
  'main_channels',
  // Réglages › Comptes (docs/hub-api.md §28): absent from a hub that predates it.
  'accounts',
  // A login filled into the remote browser's page from the user's passwords: absent before.
  'password_fill',
  // Long-term goals and the Activity view (docs/hub-api.md §30): absent from a hub that predates it.
  'goals',
  // Projects: plans of dated steps whose validated ones are reminders (§33); absent before.
  'projects',
  // Talking to a session and starting one from the app (§8.4): absent from a hub that predates it.
  'sessions_remote',
] as const;

export type Feature = (typeof FEATURES)[number];

export interface About {
  assistant_name: string;
  /** BCP 47 codes, the server's own language first: the app speaks it unless the device chose. */
  languages: string[];
  /** Absent: every feature. */
  features?: string[];
  /**
   * What the server's API may be relied on for (docs/compat.md). Absent: 0, a server of 1.3.0
   * or before. A screen that needs a route a level brought checks `apiLevel()` first, and
   * still reads a `404` as "not on this server".
   */
  api_level?: number;
  /** The server's release ("1.4.0"), told to a paired device only. */
  version?: string;
}

export function getAbout(client: HubClient): Promise<About> {
  return client.request<About>('/about');
}
