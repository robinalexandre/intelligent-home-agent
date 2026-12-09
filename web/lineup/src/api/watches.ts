/**
 * Veilles (docs/hub-api.md §26, `hub_watches.py`): searches and prices the user follows across
 * sites. The hub sends data only (codes, numbers, instants); the words are the app's. Offers'
 * titles, places and sites are web content written by others: text only, links as links.
 */

import { queryOptions } from '@tanstack/react-query';
import { newIdempotencyKey, type HubClient } from './client';

export const WATCH_KINDS = ['object', 'property', 'car', 'trip', 'hotel', 'other'] as const;
export type WatchKind = (typeof WATCH_KINDS)[number];

export const WATCH_EVERY = ['hour', '3 hours', '6 hours', '12 hours', 'day', '3 days', 'week'] as const;
export type WatchEvery = (typeof WATCH_EVERY)[number];

export const CONDITIONS = ['any', 'new', 'used'] as const;
export type Condition = (typeof CONDITIONS)[number];

/** `pending` before the first look; an unknown value from a newer hub shows no status line. */
export type WatchStatus = 'pending' | 'ok' | 'needs_computer' | 'budget_reached' | 'failing' | 'paused';

export interface WatchPrice {
  price: number;
  currency: string;
}

export interface WatchSummary {
  id: string;
  name: string;
  query: string;
  kind: string;
  paused: boolean;
  every: string;
  at: string;
  status: string;
  best: (WatchPrice & { site: string; offer_id: string }) | null;
  /** The best price now against the run before. */
  change: { amount: number; percent: number } | null;
  /** Groups first seen since the user last opened the watch. */
  new_count: number;
  offer_count: number;
  last_run: string | null;
  next_run: string | null;
}

export interface WatchCriteria {
  max_price: number | null;
  currency: string;
  place: string;
  radius_km: number | null;
  date_from: string;
  date_to: string;
  condition: string;
}

export interface WatchAlerts {
  new: boolean;
  drop_percent: number | null;
  below: number | null;
  back_in_stock: boolean;
}

export interface WatchSite {
  source: string;
  label: string;
  how: string;
  status: string;
  count: number;
  checked: string | null;
}

export interface PricePoint {
  at: string;
  price: number | null;
}

export interface WatchOffer {
  id: string;
  site: string;
  title: string;
  price: number | null;
  currency: string;
  url: string;
  place: string;
  listed: string;
  available: boolean | null;
  condition: string;
  first_seen: string;
  last_seen: string;
  new: boolean;
  /** Its words speak to an assistant: kept as data, marked. */
  flagged: boolean;
  history: PricePoint[];
}

export interface WatchGroup {
  id: string;
  title: string;
  best: { price: number | null; currency: string };
  offers: WatchOffer[];
}

export interface WatchDetail extends WatchSummary {
  criteria: WatchCriteria;
  alerts: WatchAlerts;
  sites: WatchSite[];
  groups: WatchGroup[];
  history: PricePoint[];
  spent: { month: string; calls: number };
  created: string | null;
}

export interface CatalogSite {
  key: string;
  label: string;
  kinds: string[];
  how: string;
  status: string;
}

export interface WatchLimits {
  watches: number;
  sites: number;
  every: string[];
  search_every_min: string;
  calls_per_run: number;
  calls_per_month: number;
}

export interface WatchList {
  watches: WatchSummary[];
  sites: CatalogSite[];
  limits: WatchLimits;
}

/** What the app sends to make a watch, or a part of it to change one. */
export interface WatchInput {
  query: string;
  name?: string;
  kind: WatchKind;
  criteria: {
    max_price?: number | null;
    currency?: string;
    place?: string;
    radius_km?: number | null;
    date_from?: string;
    date_to?: string;
    condition?: Condition;
  };
  sites: string[];
  every: WatchEvery;
  at?: string;
  alerts: { new: boolean; drop_percent: number | null; below: number | null; back_in_stock: boolean };
}

export function watchesQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['watches'] as const,
    queryFn: () => client.request<WatchList>('/watches'),
  });
}

export function watchQuery(client: HubClient, id: string) {
  return queryOptions({
    queryKey: ['watches', id] as const,
    queryFn: () => client.request<{ watch: WatchDetail }>(`/watches/${encodeURIComponent(id)}`),
  });
}

export function createWatch(client: HubClient, input: WatchInput, key = newIdempotencyKey()) {
  return client.request<{ watch: WatchDetail }>('/watches', { method: 'POST', body: input, idempotencyKey: key });
}

/** Fields left out stay; `paused` alone pauses or resumes. */
export function updateWatch(client: HubClient, id: string, change: Partial<WatchInput> & { paused?: boolean }) {
  return client.request<{ watch: WatchDetail }>(`/watches/${encodeURIComponent(id)}`, { method: 'PATCH', body: change });
}

/** Gone for good, with its offers. */
export function deleteWatch(client: HubClient, id: string) {
  return client.request<void>(`/watches/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

/** The user opened it: none of its offers is new any more. */
export function markWatchSeen(client: HubClient, id: string) {
  return client.request<{ watch: WatchSummary }>(`/watches/${encodeURIComponent(id)}/seen`, { method: 'POST', body: {} });
}
