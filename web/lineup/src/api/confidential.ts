/**
 * The confidential lists (`GET /settings`, `PUT /settings`, docs/hub-api.md §3): the sites, the
 * repositories and the computers whose items are filed as Pro. A hub that predates them leaves
 * the lists out of its answer.
 */

import { queryOptions } from '@tanstack/react-query';
import type { HubClient } from './client';

export const CONFIDENTIAL_KEYS = ['pro_hosts', 'pro_repos', 'pro_machines'] as const;
export type ConfidentialKey = (typeof CONFIDENTIAL_KEYS)[number];

export type ConfidentialLists = Record<ConfidentialKey, string[]>;

export interface HubSettings extends Partial<ConfidentialLists> {
  pro_groups: string[];
  timezone: string;
}

export const settingsQuery = (client: HubClient) =>
  queryOptions({
    queryKey: ['settings'] as const,
    queryFn: () => client.request<HubSettings>('/settings'),
  });

/** Replaces one list; the hub keeps the others, in the form it compares them. */
export function setConfidentialList(client: HubClient, key: ConfidentialKey, names: string[]): Promise<HubSettings> {
  return client.request<HubSettings>('/settings', { method: 'PUT', body: { [key]: names } });
}

/** Whether the hub answered the three lists. */
export function hasConfidential(settings: HubSettings | undefined): settings is HubSettings & ConfidentialLists {
  return !!settings && CONFIDENTIAL_KEYS.every((key) => Array.isArray(settings[key]));
}
