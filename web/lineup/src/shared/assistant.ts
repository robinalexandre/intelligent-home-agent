/**
 * The assistant's name and the features this server offers (`GET /about`), kept on this
 * device so the first screen already has them. Copy that names the assistant reads it
 * through `assistantName()` and the French helpers below, at render time; `AboutProvider`
 * asks the server and draws the app again when they change.
 */

import type { About, Feature } from '../api/about';
import { localValue } from './localValue';

export const DEFAULT_ABOUT: About = { assistant_name: 'Assistant', languages: ['fr'] };

export function readAbout(raw: unknown): About | null {
  const about = raw as Partial<About> | null;
  if (!about || typeof about.assistant_name !== 'string' || !about.assistant_name.trim()) return null;
  const languages = Array.isArray(about.languages) ? about.languages.filter((l) => typeof l === 'string') : [];
  const features = Array.isArray(about.features) ? about.features.filter((f) => typeof f === 'string') : undefined;
  return {
    assistant_name: about.assistant_name.trim().slice(0, 40),
    languages,
    ...(features ? { features } : {}),
  };
}

export const aboutStore = localValue<About>('lineup.about.v1', DEFAULT_ABOUT, readAbout);

export const assistantName = (): string => aboutStore.get().assistant_name;

/** A word French elides before: a vowel, accented or not, or an h (taken as mute). */
const elides = (word: string) => /^[aeiouyhàâäéèêëîïôöùûüœæ]/i.test(word.trim());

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

/** Whether the server offers a feature; a server that does not say offers them all. */
export function offers(feature: Feature): boolean {
  const features = aboutStore.get().features;
  return features === undefined || features.includes(feature);
}
