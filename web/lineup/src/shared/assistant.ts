/**
 * The assistant's name and the features this server offers (`GET /about`), kept on this
 * device so the first screen already has them. Copy that names the assistant reads it
 * through `assistantName()` and the French helpers below, at render time; `AboutProvider`
 * asks the server and draws the app again when they change.
 */

import type { About, Feature } from '../api/about';
import { localValue } from './localValue';

/** No language before the hub answers: the app then speaks the browser's (`i18n.ts`). */
export const DEFAULT_ABOUT: About = { assistant_name: 'Assistant', languages: [] };

export function readAbout(raw: unknown): About | null {
  const about = raw as Partial<About> | null;
  if (!about || typeof about.assistant_name !== 'string' || !about.assistant_name.trim()) return null;
  const languages = Array.isArray(about.languages) ? about.languages.filter((l) => typeof l === 'string') : [];
  const features = Array.isArray(about.features) ? about.features.filter((f) => typeof f === 'string') : undefined;
  const level = about.api_level;
  const apiLevel = typeof level === 'number' && Number.isInteger(level) && level >= 0 ? level : undefined;
  const version = typeof about.version === 'string' && /^\d+\.\d+\.\d+$/.test(about.version) ? about.version : undefined;
  return {
    assistant_name: about.assistant_name.trim().slice(0, 40),
    languages,
    ...(features ? { features } : {}),
    ...(apiLevel !== undefined ? { api_level: apiLevel } : {}),
    ...(version ? { version } : {}),
  };
}

export const aboutStore = localValue<About>('lineup.about.v1', DEFAULT_ABOUT, readAbout);

export const assistantName = (): string => aboutStore.get().assistant_name;

/** A word French elides before: a vowel, accented or not, or an h (taken as mute). */
const elides = (word: string) => /^[aeiouyhàâäéèêëîïôöùûüœæ]/i.test(word.trim());

/*
 * The French helpers below are for the French tables only. English needs no elision: its
 * tables write `assistantName()` as it is, and `possessive()` for "Sam’s".
 */

/**
 * « que », « de », « le » or « la » before a name, elided where French says so (HubCore
 * `French.before`): « qu’Alma », « que Sam », « d’Élise », « l’Hugo ».
 */
export function before(word: 'que' | 'de' | 'le' | 'la', name: string): string {
  return elides(name) ? `${word.slice(0, -1)}’${name}` : `${word} ${name}`;
}

/** « d’Assistant », « de Sam ». */
export const ofAssistant = (): string => before('de', assistantName());

/** « qu’Assistant », « que Sam ». */
export const thatAssistant = (): string => before('que', assistantName());

/** English possessive: "Sam’s", "Alma’s", "James’s". */
export const possessive = (name: string): string => `${name}’s`;

/** "Sam’s", for the English tables. */
export const assistantPossessive = (): string => possessive(assistantName());

/** The server's API level (docs/compat.md); 0 for a server that does not say (1.3.0 and before). */
export const apiLevel = (): number => aboutStore.get().api_level ?? 0;

/** The server's release, when it told this device; null for an older server. */
export const serverVersion = (): string | null => aboutStore.get().version ?? null;

/** Whether the server offers a feature; a server that does not say offers them all. */
export function offers(feature: Feature): boolean {
  const features = aboutStore.get().features;
  return features === undefined || features.includes(feature);
}
