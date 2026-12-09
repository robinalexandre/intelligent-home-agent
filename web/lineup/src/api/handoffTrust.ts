/**
 * Asking a computer to run by itself what the hub signs (docs/hub-api.md §6.2, API level 6).
 * The app can only ask: only that computer approves, with a line run there.
 */

import { queryOptions } from '@tanstack/react-query';
import { language } from '../shared/i18n';
import { newIdempotencyKey, type HubClient } from './client';

export type TrustStatus = 'none' | 'waiting' | 'approved' | 'refused' | 'withdrawn' | 'outdated';

export interface TrustRequest {
  id: string;
  requested_at: string | null;
  requested_by: string | null;
  closed_at: string | null;
  /** The line the computer runs to say yes; the app only shows it. */
  approve: string;
  refuse: string;
}

export interface TrustComputer {
  computer: string;
  status: TrustStatus | string;
  published: boolean;
  request: TrustRequest | null;
}

export interface HandoffTrust {
  signer: string;
  fingerprint: string;
  computers: TrustComputer[];
}

export const TRUST_LEVEL = 6;

export function handoffTrustQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['handoff-trust'] as const,
    queryFn: () => client.request<HandoffTrust>('/handoff-trust', { query: { lang: language() } }),
  });
}

export async function askComputer(client: HubClient, computer: string, key = newIdempotencyKey()): Promise<TrustComputer> {
  const answer = await client.request<{ computer: TrustComputer }>('/handoff-trust/requests', {
    method: 'POST',
    query: { lang: language() },
    body: { for: computer },
    idempotencyKey: key,
  });
  return answer.computer;
}

export async function withdrawRequest(client: HubClient, id: string): Promise<TrustComputer> {
  const answer = await client.request<{ computer: TrustComputer }>(`/handoff-trust/requests/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    query: { lang: language() },
  });
  return answer.computer;
}
