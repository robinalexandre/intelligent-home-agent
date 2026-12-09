/**
 * The optional features of the hub (`GET /features`, `PUT /features/{name}`, docs/hub-api.md
 * §2.5): which are on, which the app may switch, and what the others need on the server.
 */

import { queryOptions } from '@tanstack/react-query';
import type { Feature } from './about';
import { language } from '../shared/i18n';
import type { HubClient } from './client';

/** The hub's name of a feature where the web app's differs (`/about` lists both). */
export function hubFeatureName(feature: Feature): string {
  return feature === 'knowledge' ? 'kb' : feature;
}

export interface FeatureState {
  name: string;
  /** In the app's language (`?lang=`). */
  label: string;
  setting: string;
  on: boolean;
  default: boolean;
  /** In `GET /about` now. */
  served: boolean;
  switchable: boolean;
  /** What to set up on the server when the app cannot turn it on. */
  missing: string | null;
  /** Part of the change waits for the server's next start. */
  restart_needed: boolean;
  /**
   * Where it is turned on and off once set up: this list, each device's notification settings
   * (push) or the server's settings. Absent from a hub that predates it.
   */
  set_in?: 'app' | 'device' | 'server';
  /** What it does, in one line. This one and the three below are absent from an older hub. */
  description?: string | null;
  /** The setup's group it belongs to (`feature_groups.py`), and that group's name. */
  group?: string | null;
  group_label?: string | null;
  /** Its page under docs/ (`meals.md`). */
  doc?: string | null;
  /** Its Configure sheet (§2.8), `null` without one; absent from a hub below API level 5. */
  configure?: FeatureConfigure | null;
  /** Why the app cannot turn it on, when it cannot (level 5). */
  not_in_app?: string | null;
}

export interface FeatureConfigure {
  /** What it needs, in one short line. */
  what: string;
  configured: boolean;
  /** False when the server's image lacks the part it needs (`not_in_app` says which). */
  available: boolean;
  test: boolean;
  applies: 'live' | 'restart';
}

export interface FeatureList {
  features: FeatureState[];
  /** Level 5: a switch or a setting waits for the next start, and whether the app may ask it. */
  restart?: { available: boolean; needed: boolean };
}

export type SettingKind = 'text' | 'url' | 'number' | 'choice' | 'toggle' | 'secret' | 'host' | 'list' | 'objects' | 'sign_in';

export interface SettingChoice {
  value: string;
  label: string;
}

/** One sub-field of an `objects` setting (a connector's name, address, token…). */
export interface SettingSubField {
  key: string;
  kind: SettingKind;
  label: string;
  required: boolean;
  placeholder?: string;
  choices?: SettingChoice[];
}

/** One setting of a sheet, as the hub describes it; a secret never has a `value`. */
export interface SettingField {
  key: string;
  kind: SettingKind | string;
  label: string;
  help: string | null;
  required: boolean;
  /** Where its value comes from: set in the app, in the server's settings, or not set. */
  from: 'app' | 'server' | null;
  value?: unknown;
  /** A secret or a sign-in: whether it is there. */
  set?: boolean;
  placeholder?: string;
  choices?: SettingChoice[];
  minimum?: number | null;
  maximum?: number | null;
  lan?: boolean;
  item?: 'text' | 'number' | 'choice';
  fields?: SettingSubField[];
  key_field?: string;
  /** A sign-in made on another screen of the app (`accounts`). */
  target?: string;
}

export interface FeatureSheet {
  name: string;
  what: string;
  configured: boolean;
  available: boolean;
  test: boolean;
  applies: 'live' | 'restart';
  one_of: string[];
  fields: SettingField[];
}

export function featureSettingsQuery(client: HubClient, name: string) {
  const lang = language();
  return queryOptions({
    queryKey: ['feature-settings', name, lang] as const,
    queryFn: async () =>
      (await client.request<{ settings: FeatureSheet }>(`/features/${encodeURIComponent(name)}/settings`, { query: { lang } }))
        .settings,
  });
}

/** Sets what changed; a key left out stays as it is, so a secret already set is never resent. */
export async function saveFeatureSettings(
  client: HubClient,
  name: string,
  values: Record<string, unknown>,
  remove: string[],
): Promise<{ feature: FeatureState; settings: FeatureSheet }> {
  return client.request<{ feature: FeatureState; settings: FeatureSheet }>(`/features/${encodeURIComponent(name)}/settings`, {
    method: 'PUT',
    query: { lang: language() },
    body: { values, remove },
  });
}

/** Tries the connection with what the sheet holds, not saved yet. */
export async function testFeatureSettings(
  client: HubClient,
  name: string,
  values: Record<string, unknown>,
): Promise<{ ok: boolean; message: string }> {
  return client.request<{ ok: boolean; message: string }>(`/features/${encodeURIComponent(name)}/test`, {
    method: 'POST',
    query: { lang: language() },
    body: { values },
  });
}

/** Asks Docker to start the server again (202); `not_available` where nothing would. */
export async function restartServer(client: HubClient): Promise<void> {
  await client.request<{ restarting: boolean }>('/restart', { method: 'POST', query: { lang: language() }, body: {} });
}

/** One thing chosen at setup that still needs an account, a key or a login (§2.6). */
export interface ToConnect {
  key: string;
  label: string;
  group: string;
  group_label: string;
  wizard: string | null;
  doc: string;
}

export function featuresQuery(client: HubClient) {
  const lang = language();
  return queryOptions({
    queryKey: ['features', lang] as const,
    queryFn: () => client.request<FeatureList>('/features', { query: { lang } }),
  });
}

/** `GET /to-connect`; a hub that predates it answers 404, which shows nothing. */
export function toConnectQuery(client: HubClient) {
  const lang = language();
  return queryOptions({
    queryKey: ['to-connect', lang] as const,
    queryFn: () => client.request<{ count: number; items: ToConnect[] }>('/to-connect', { query: { lang } }),
    retry: false,
  });
}

export async function switchFeature(client: HubClient, name: string, on: boolean): Promise<FeatureState> {
  const answer = await client.request<{ feature: FeatureState }>(`/features/${encodeURIComponent(name)}`, {
    method: 'PUT',
    query: { lang: language() },
    body: { on },
  });
  return answer.feature;
}
