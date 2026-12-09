/**
 * Réglages › Fonctionnalités as the user reads it (docs/hub-api.md §2.5): each feature in one of
 * four states, listed in the setup's ten groups.
 *
 * The state comes from what the hub says, in this order: `set_in: device` (push) is set on each
 * phone; something `missing` that no sheet sets up means it is still to connect on the server;
 * otherwise it is on or off, with a switch when the hub lets the app switch it or set it up from
 * its Configure sheet (§2.8). A hub may serve a feature without letting the app switch it, so
 * "not switchable" never means "to set up".
 */

import type { FeatureState } from '../../api/features';

export type FeatureKind = 'on' | 'off' | 'connect' | 'device';

/** The setup's groups, in its order (`src/lineup_agent/feature_groups.py`). */
export const GROUP_ORDER = [
  'learns',
  'talk',
  'mail_calendar',
  'files',
  'home_car',
  'health_outdoors',
  'places',
  'work_code',
  'money',
  'web_browser',
] as const;

const DOCS = 'https://lineup-agent.tech/docs/';

export function setIn(feature: FeatureState): 'app' | 'device' | 'server' {
  return feature.set_in ?? (feature.name === 'push' ? 'device' : 'app');
}

/** It has a Configure sheet the app can use here (API level 5, §2.8). */
export function configurable(feature: FeatureState): boolean {
  return feature.configure?.available === true;
}

/**
 * A feature still to set up that its sheet sets up reads as off, with a switch that opens the
 * sheet: never as one to connect on the server.
 */
export function featureKind(feature: FeatureState): FeatureKind {
  if (feature.missing && !configurable(feature)) return 'connect';
  if (setIn(feature) === 'device') return 'device';
  return feature.on ? 'on' : 'off';
}

/** A switch only where the app may change it, or set it up first from its sheet. */
export function hasSwitch(feature: FeatureState): boolean {
  const kind = featureKind(feature);
  return (feature.switchable || configurable(feature)) && (kind === 'on' || kind === 'off');
}

/** Turned on, it first needs its sheet filled in. */
export function needsSetUp(feature: FeatureState): boolean {
  return configurable(feature) && !feature.configure?.configured && !feature.switchable;
}

export interface FeatureGroup {
  key: string;
  /** `null` when the hub names no group for any feature: one list, no heading. */
  label: string | null;
  features: FeatureState[];
}

/**
 * The features by group, in the setup's order; in a group, the ones still to connect last. A
 * feature with no group (an older hub, a feature newer than this app) goes under `other`.
 */
export function groupFeatures(features: FeatureState[], other: string): FeatureGroup[] {
  const byKey = new Map<string, FeatureGroup>();
  for (const feature of features) {
    const key = feature.group ?? '';
    const group = byKey.get(key) ?? { key, label: feature.group_label ?? null, features: [] };
    group.features.push(feature);
    byKey.set(key, group);
  }
  const rank = (key: string) => {
    const at = (GROUP_ORDER as readonly string[]).indexOf(key);
    if (key === '') return GROUP_ORDER.length + 1;
    return at === -1 ? GROUP_ORDER.length : at;
  };
  const groups = [...byKey.values()].sort((a, b) => rank(a.key) - rank(b.key));
  for (const group of groups) {
    group.features.sort((a, b) => Number(featureKind(a) === 'connect') - Number(featureKind(b) === 'connect'));
    if (group.key === '') group.label = groups.length > 1 ? other : null;
  }
  return groups;
}

/** Lower case, accents dropped: « Équipe » and "equipe" match. */
export function fold(text: string): string {
  return text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

/**
 * Whether a feature answers the search: every word of it in the feature's name, its line, what
 * it still needs or its group, in the words the hub sent (the user's language).
 */
export function matchesSearch(feature: FeatureState, query: string): boolean {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (words.length === 0) return true;
  const haystack = fold(
    [
      feature.label,
      feature.name.replace(/_/g, ' '),
      feature.description,
      feature.missing,
      feature.configure?.what,
      feature.not_in_app,
      feature.group_label,
    ]
      .filter(Boolean)
      .join(' '),
  );
  return words.every((word) => haystack.includes(word));
}

/** The groups holding a match, each with its matches only; all of them for an empty search. */
export function searchGroups(groups: FeatureGroup[], query: string): FeatureGroup[] {
  if (!query.trim()) return groups;
  return groups
    .map((group) => ({ ...group, features: group.features.filter((feature) => matchesSearch(feature, query)) }))
    .filter((group) => group.features.length > 0);
}

/** How many features a group holds and how many of them are on, for its folded heading. */
export function groupCounts(group: FeatureGroup): { total: number; on: number } {
  return { total: group.features.length, on: group.features.filter((f) => featureKind(f) === 'on').length };
}

/** The published page of a doc (`meals.md` → …/docs/meals/). */
export function docUrl(doc: string | null | undefined): string | null {
  if (!doc) return null;
  const name = doc.replace(/#.*$/, '').replace(/\.md$/, '');
  return /^[a-z0-9-]+$/.test(name) ? `${DOCS}${name}/` : null;
}
