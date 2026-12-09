/**
 * Sending emails (feature `mail_send`): the assistant sends an existing draft only after the
 * user's tap on that exact email in the chat, then holds it a few seconds so it can still be
 * cancelled. Per mailbox, sending is off until the user turns it on here. Every route answers
 * `404 not_found` while the feature is off: check `offers('mail_send')` first.
 */

import { queryOptions } from '@tanstack/react-query';
import type { HubClient } from './client';
import { isHubError } from './errors';
import type { Instant } from './types';

export interface SendAccount {
  name: string;
  address: string | null;
  /** False when the hub cannot send from this mailbox; `why` says what is missing. */
  can_send: boolean;
  send: boolean;
  why: string | null;
}

export interface SendAccounts {
  accounts: SendAccount[];
  per_hour: number;
  undo_seconds: number;
}

/** Known values; anything else shows neutrally. */
export type SendStatus = 'sent' | 'failed' | 'cancelled' | 'held';

export interface SendActivity {
  id: string;
  at: Instant | null;
  account: string;
  from: string;
  to: string[];
  cc: string[];
  bcc: string[];
  subject: string;
  attachments: string[];
  status: SendStatus | string;
  error: string | null;
  sent_copy: 'saved' | 'by_provider' | 'not_saved' | string | null;
  draft: 'in_trash' | 'kept' | string | null;
}

export interface SendActivityList {
  days: number;
  sends: SendActivity[];
}

export interface HoldState {
  id: string;
  state: string;
}

export function sendAccountsQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['mail-send', 'accounts'] as const,
    queryFn: () => client.request<SendAccounts>('/mail/send/accounts'),
  });
}

export function sendActivityQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['mail-send', 'activity'] as const,
    queryFn: () => client.request<SendActivityList>('/mail/send/activity'),
  });
}

/** `409 cannot_send` when the hub cannot send from it (no SMTP server known). */
export function setAccountSend(client: HubClient, name: string, send: boolean) {
  return client.request<{ account: SendAccount }>(`/mail/send/accounts/${encodeURIComponent(name)}`, {
    method: 'PUT',
    body: { send },
  });
}

/** Stops a held send. `409 too_late` once it has gone; `404` once the hold is gone. */
export function cancelHold(client: HubClient, hold: string) {
  return client.request<{ hold: HoldState }>(`/mail/send/holds/${encodeURIComponent(hold)}/cancel`, {
    method: 'POST',
    body: {},
    idempotencyKey: false,
  });
}

/**
 * The hub's own code of a refusal this client has no name for (`too_late`, `cannot_send`):
 * the envelope's `code` (docs/hub-api.md §1.1), or a nested `error.code`.
 */
export function refusalCode(error: unknown): string | null {
  if (!isHubError(error) || !error.body) return null;
  const body = error.body as { code?: unknown; error?: { code?: unknown } };
  if (typeof body.code === 'string') return body.code;
  return typeof body.error?.code === 'string' ? body.error.code : null;
}
