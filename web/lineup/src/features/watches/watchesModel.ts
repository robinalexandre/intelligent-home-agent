/** What the Veilles screen computes: prices in words, the form's draft and its checks. */

import {
  CONDITIONS,
  WATCH_EVERY,
  WATCH_KINDS,
  type CatalogSite,
  type Condition,
  type PricePoint,
  type WatchDetail,
  type WatchEvery,
  type WatchInput,
  type WatchKind,
} from '../../api/watches';
import { locale } from '../../shared/i18n';
import { watchesCopy as copy } from './copy';

export const MAX_SITES = 8;
const SEARCH_EVERY_MIN_HOURS = 3;
const EVERY_HOURS: Record<WatchEvery, number> = {
  hour: 1,
  '3 hours': 3,
  '6 hours': 6,
  '12 hours': 12,
  day: 24,
  '3 days': 72,
  week: 168,
};
const DOMAIN = /^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/;
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;

/** "1 450 €", "$642", "529" without a currency; an unknown code is written after the number. */
export function money(price: number | null | undefined, currency: string): string {
  if (price === null || price === undefined) return '—';
  const digits = Number.isInteger(price) ? 0 : 2;
  if (!currency) return new Intl.NumberFormat(locale(), { maximumFractionDigits: digits }).format(price);
  try {
    return new Intl.NumberFormat(locale(), {
      style: 'currency',
      currency,
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(price);
  } catch {
    return `${new Intl.NumberFormat(locale(), { maximumFractionDigits: digits }).format(price)} ${currency}`;
  }
}

function percent(value: number): string {
  return new Intl.NumberFormat(locale(), { style: 'percent', maximumFractionDigits: 1 }).format(value / 100);
}

/** The change of the best price since the run before, in words, and which way it went. */
export function changeText(
  change: { amount: number; percent: number } | null,
  currency: string,
): { text: string; tone: 'ok' | 'attention' } | null {
  if (!change) return null;
  if (change.amount === 0) return null;
  const amount = money(Math.abs(change.amount), currency);
  const share = percent(Math.abs(change.percent));
  return change.amount < 0 ? { text: copy.down(amount, share), tone: 'ok' } : { text: copy.up(amount, share), tone: 'attention' };
}

/** The status line of a watch, none when it runs fine (or the hub says something unknown). */
export function statusLine(status: string): string | null {
  return copy.status[status] ?? null;
}

export function kindLabel(kind: string): string {
  return copy.kind[kind] ?? copy.kind.other!;
}

export function everyLabel(every: string, at: string): string {
  const words = copy.every[every] ?? every;
  return EVERY_HOURS[every as WatchEvery] >= 24 && TIME.test(at) ? copy.everyAt(words, at) : words;
}

export function siteLabel(source: string, label: string): string {
  return source === 'any' ? copy.anySite : label;
}

/** The points of a sparkline, priced ones only, as an SVG path in a `width` × `height` box. */
export function sparkPath(points: PricePoint[], width: number, height: number): { path: string; last: [number, number] } | null {
  const priced = points.filter((p): p is { at: string; price: number } => typeof p.price === 'number');
  if (priced.length === 0) return null;
  const prices = priced.map((p) => p.price);
  const low = Math.min(...prices);
  const high = Math.max(...prices);
  const pad = 3;
  const y = (price: number) => (high === low ? height / 2 : pad + ((high - price) / (high - low)) * (height - 2 * pad));
  const step = priced.length > 1 ? (width - 2 * pad) / (priced.length - 1) : 0;
  const coords = priced.length > 1 ? priced.map((p, i) => [pad + i * step, y(p.price)] as [number, number]) : [
    [pad, y(priced[0]!.price)] as [number, number],
    [width - pad, y(priced[0]!.price)] as [number, number],
  ];
  const path = coords.map(([x, py], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(1)} ${py.toFixed(1)}`).join(' ');
  return { path, last: coords[coords.length - 1]! };
}

export interface WatchDraft {
  query: string;
  name: string;
  kind: WatchKind;
  maxPrice: string;
  currency: string;
  place: string;
  radius: string;
  from: string;
  to: string;
  condition: Condition;
  any: boolean;
  catalog: string[];
  /** Domains and addresses, one per line. */
  other: string;
  every: WatchEvery;
  at: string;
  alertNew: boolean;
  drop: string;
  below: string;
  stock: boolean;
}

export function emptyDraft(currency = 'EUR'): WatchDraft {
  return {
    query: '',
    name: '',
    kind: 'object',
    maxPrice: '',
    currency,
    place: '',
    radius: '',
    from: '',
    to: '',
    condition: 'any',
    any: true,
    catalog: [],
    other: '',
    every: 'day',
    at: '09:00',
    alertNew: true,
    drop: '',
    below: '',
    stock: false,
  };
}

const text = (value: number | null | undefined) => (value === null || value === undefined ? '' : String(value));

export function draftOf(watch: WatchDetail, catalog: CatalogSite[]): WatchDraft {
  const keys = new Set(catalog.map((site) => site.key));
  const sources = watch.sites.map((site) => site.source);
  return {
    query: watch.query,
    name: watch.name === watch.query ? '' : watch.name,
    kind: (WATCH_KINDS as readonly string[]).includes(watch.kind) ? (watch.kind as WatchKind) : 'other',
    maxPrice: text(watch.criteria.max_price),
    currency: watch.criteria.currency,
    place: watch.criteria.place,
    radius: text(watch.criteria.radius_km),
    from: watch.criteria.date_from,
    to: watch.criteria.date_to,
    condition: (CONDITIONS as readonly string[]).includes(watch.criteria.condition) ? (watch.criteria.condition as Condition) : 'any',
    any: sources.includes('any'),
    catalog: sources.filter((source) => source !== 'any' && keys.has(source)),
    other: sources.filter((source) => source !== 'any' && !keys.has(source)).join('\n'),
    every: (WATCH_EVERY as readonly string[]).includes(watch.every) ? (watch.every as WatchEvery) : 'day',
    at: TIME.test(watch.at) ? watch.at : '09:00',
    alertNew: watch.alerts.new,
    drop: text(watch.alerts.drop_percent),
    below: text(watch.alerts.below),
    stock: watch.alerts.back_in_stock,
  };
}

function positive(value: string): number | null | undefined {
  const trimmed = value.trim().replace(',', '.');
  if (!trimmed) return null;
  const number = Number(trimmed);
  return Number.isFinite(number) && number > 0 ? number : undefined;
}

/** A source typed by the user: what kind it is, as the hub reads it, or null. */
export function sourceKind(value: string, catalog: CatalogSite[]): 'any' | 'catalog' | 'address' | 'site' | null {
  const lowered = value.trim().toLowerCase();
  if (lowered === 'any') return 'any';
  if (catalog.some((site) => site.key === lowered)) return 'catalog';
  if (/^https?:\/\//.test(lowered)) {
    try {
      const url = new URL(value.trim());
      return url.pathname === '/' && !url.search ? 'site' : 'address';
    } catch {
      return null;
    }
  }
  return DOMAIN.test(lowered.replace(/^www\./, '').replace(/\/$/, '')) ? 'site' : null;
}

/** The body the hub takes, or the first problem in words. */
export function inputOf(draft: WatchDraft, catalog: CatalogSite[]): { input: WatchInput } | { error: string } {
  const query = draft.query.trim();
  if (!query) return { error: copy.form.error.query };
  const numbers = [draft.maxPrice, draft.radius, draft.drop, draft.below].map(positive);
  if (numbers.some((n) => n === undefined)) return { error: copy.form.error.number };
  const [maxPrice = null, radius = null, drop = null, below = null] = numbers as (number | null)[];
  if (draft.from && draft.to && draft.to < draft.from) return { error: copy.form.error.dates };
  const others = draft.other
    .split(/\n+/)
    .map((line) => line.trim())
    .filter(Boolean);
  for (const other of others) {
    if (sourceKind(other, catalog) === null) return { error: copy.form.error.site(other) };
  }
  const sites = [...new Set([...(draft.any ? ['any'] : []), ...draft.catalog, ...others])];
  if (sites.length === 0 || sites.length > MAX_SITES) return { error: copy.form.error.sites(MAX_SITES) };
  const searches = sites.some((site) => site === 'any' || sourceKind(site, catalog) === 'site');
  if (searches && EVERY_HOURS[draft.every] < SEARCH_EVERY_MIN_HOURS) {
    return { error: copy.form.error.tooOften((copy.every['3 hours'] ?? '3 hours').toLowerCase()) };
  }
  return {
    input: {
      query,
      ...(draft.name.trim() ? { name: draft.name.trim() } : {}),
      kind: draft.kind,
      criteria: {
        max_price: maxPrice,
        currency: draft.currency.trim().toUpperCase(),
        place: draft.place.trim(),
        radius_km: radius === null ? null : Math.round(radius),
        date_from: draft.from,
        date_to: draft.to,
        condition: draft.condition,
      },
      sites,
      every: draft.every,
      at: draft.at,
      alerts: { new: draft.alertNew, drop_percent: drop, below, back_in_stock: draft.stock },
    },
  };
}
