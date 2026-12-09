/** Freshness of a source (DESIGN §4.4, docs/hub-api.md §4), as HubDesign `Freshness`. */

import type { SourceFreshness, SourceName } from '../api/types';
import { commonCopy } from './copy';
import { agoAge, clock, duration, parseInstant, shortDate } from './format';

export type FreshnessLevel = 'fresh' | 'aging' | 'stale';

const MIN = 60_000;
const HOUR = 60 * MIN;

/** Plain under the first threshold, amber chip under the second, banner past it. */
const THRESHOLDS: Record<SourceName, [number, number]> = {
  github: [30 * MIN, 2 * HOUR],
  ado: [4 * HOUR, 24 * HOUR],
  gitlab: [30 * MIN, 2 * HOUR],
  notes: [15 * MIN, 2 * HOUR],
  kb: [2 * HOUR, 24 * HOUR],
};

export interface Freshness {
  source: SourceName;
  value: SourceFreshness;
}

export function sourceName(source: SourceName): string {
  return commonCopy.source[source];
}

export function level(f: Freshness, now: Date = new Date()): FreshnessLevel {
  const at = parseInstant(f.value.refreshed_at);
  if (!at) return 'stale';
  const [plain, banner] = THRESHOLDS[f.source];
  const age = now.getTime() - at.getTime();
  if (age < plain) return 'fresh';
  if (age < banner) return 'aging';
  return 'stale';
}

/** "GitHub · il y a 4 min", "Azure DevOps · windows, il y a 3 h". */
export function chipText(f: Freshness, now: Date = new Date()): string {
  const copy = commonCopy.freshness;
  const name = sourceName(f.source);
  const at = parseInstant(f.value.refreshed_at);
  if (!at) return copy.chip(name, copy.never);
  const age = agoAge(at, now);
  // Azure DevOps is read by one computer, named after its sync name.
  let text = f.source === 'ado' && f.value.refreshed_by ? copy.chipBy(name, f.value.refreshed_by, age) : copy.chip(name, age);
  if (f.value.low_power) text += copy.lowPower;
  return text;
}

/** "Actualisé le 26 nov. à 14:32 par mac." */
export function detailText(f: Freshness, now: Date = new Date()): string {
  const copy = commonCopy.freshness;
  const at = parseInstant(f.value.refreshed_at);
  if (!at) return copy.never;
  const by = f.value.refreshed_by;
  return by ? copy.detail(shortDate(at, now), clock(at), by) : copy.detailNoMachine(shortDate(at, now), clock(at));
}

/** The banner sentence once the source is past its banner threshold, else null. */
export function bannerText(f: Freshness, now: Date = new Date()): string | null {
  if (level(f, now) !== 'stale') return null;
  const at = parseInstant(f.value.refreshed_at);
  const span = at ? duration(now.getTime() - at.getTime()) : '?';
  const copy = commonCopy.freshness;
  if (f.source === 'ado') return copy.bannerAdo(span);
  if (f.source === 'notes') return copy.bannerStaleNotes(span);
  return copy.bannerStale(sourceName(f.source), span);
}
