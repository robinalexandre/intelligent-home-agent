/**
 * The chat with the assistant (docs/hub-api.md §20): the `lineup` thread every paired app
 * shares, its turns, its event stream, and the actions that wait for the user's go.
 *
 * The event stream is read with `fetch`, never `EventSource`: the token goes in the
 * `Authorization` header and never in a URL.
 */

import { API_PREFIX, newIdempotencyKey, type HubClient } from './client';
import { currentStepUp } from '../auth/passkey';
import { HubError } from './errors';
import { STEP_UP_HEADER } from './location';
import type { Instant } from './types';

export type MessageKind = 'text' | 'voice' | 'progress' | 'report' | 'proposals' | 'choice' | 'result' | 'notice';
export type ItemStatus = 'pending' | 'running' | 'done' | 'failed' | 'declined' | 'expired';
/** What the request that parked an action had read (§20.5). */
export type ReadKind = 'none' | 'others' | 'hostile';

export interface ChatFile {
  name: string;
  mimetype: string;
  size: number;
  sha256: string;
}

export interface CardItem {
  number: number;
  rev: string;
  summary: string;
  read: ReadKind;
  status: ItemStatus;
  note: string | null;
  /** A `send_email_draft` write: the email as it will go (feature `mail_send`); read with `emailOf`. */
  email?: unknown;
  /** The send held after the go, cancellable until `undo_until`. */
  hold?: string | null;
  undo_until?: Instant | null;
}

export interface EmailAttachment {
  name: string;
  type: string | null;
  size: number | null;
}

/** The email an approval would send, exactly: who, the subject, the start of the text, its files. */
export interface EmailPreview {
  account: string | null;
  from: string;
  to: string[];
  cc: string[];
  bcc: string[];
  /** How many distinct addresses it goes to; null from a hub that does not say. */
  recipients: number | null;
  subject: string;
  /** The whole text, line breaks kept. */
  preview: string;
  attachments: EmailAttachment[];
  /** What the go names to say this card was shown. */
  digest: string;
}

const DIGEST = /^[0-9a-f]{64}$/;

/**
 * Whether a card item is an email to send, drawable or not: one this app can't draw is still
 * never approved, only declined.
 */
export function isEmailItem(item: Pick<CardItem, 'email'>): boolean {
  return item.email !== undefined && item.email !== null;
}

const strings = (value: unknown): string[] | null =>
  Array.isArray(value) && value.every((entry) => typeof entry === 'string') ? (value as string[]) : null;

const count = (value: unknown): value is number => typeof value === 'number' && Number.isInteger(value) && value >= 0;

/**
 * The email of a card item, or null when there is none or this app can't draw all of it. Every
 * field the digest covers is read strictly: one missing or of another shape (a cc that is not a
 * list, a file without its type or size, no digest) and there is no card, since a field shown
 * empty would be approved unseen. Such an item is never approved here (`isEmailItem`), only
 * declined (docs/hub-api.md §27). Only the count may be missing: the lists shown give it.
 */
export function emailOf(item: Pick<CardItem, 'email'>): EmailPreview | null {
  const raw = item.email;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const email = raw as Record<string, unknown>;
  const to = strings(email.to);
  const cc = strings(email.cc);
  const bcc = strings(email.bcc);
  if (typeof email.account !== 'string' || typeof email.from !== 'string') return null;
  if (typeof email.subject !== 'string' || typeof email.preview !== 'string') return null;
  if (!to || !cc || !bcc || to.length + cc.length + bcc.length === 0) return null;
  if (typeof email.digest !== 'string' || !DIGEST.test(email.digest)) return null;
  if (email.recipients !== undefined && !(count(email.recipients) && email.recipients > 0)) return null;
  if (!Array.isArray(email.attachments)) return null;
  const attachments: EmailAttachment[] = [];
  for (const entry of email.attachments as unknown[]) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return null;
    const { name, type, size } = entry as { name?: unknown; type?: unknown; size?: unknown };
    if (typeof name !== 'string' || typeof type !== 'string' || !count(size)) return null;
    attachments.push({ name, type, size });
  }
  return {
    account: email.account,
    from: email.from,
    to,
    cc,
    bcc,
    recipients: count(email.recipients) ? email.recipients : null,
    subject: email.subject,
    preview: email.preview,
    attachments,
    digest: email.digest,
  };
}

export interface Choice {
  id: string;
  question: string;
  options: string[];
  multiple: boolean;
  answered: string[] | null;
  /** Asked in another chat (whatsapp, telegram) too: the reply comes there. Absent from older hubs. */
  thread?: string | null;
}

export interface ChatMessage {
  id: string;
  seq: number;
  role: 'user' | 'assistant';
  kind: MessageKind;
  text: string;
  files: ChatFile[];
  transcript: string | null;
  created_at: Instant;
  turn: string | null;
  device: string | null;
  reply_to: string | null;
  mark: 'waiting' | 'done' | 'failed' | null;
  items: CardItem[];
  choice: Choice | null;
  /** What the request that wrote it had read; missing from an older hub (§20.2). */
  read?: ReadKind;
  /** Said after a location tool: hidden from this browser until a passkey check (§2.7). */
  positions?: boolean;
}

/** A message's read level, an assistant's message from a hub that does not say counting as `others`. */
export function readOf(message: ChatMessage): ReadKind {
  return message.read ?? (message.role === 'user' ? 'none' : 'others');
}

export type TurnStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled';

export interface Turn {
  id: string;
  status: TurnStatus;
  message: string | null;
  reply: string | null;
  created_at: Instant;
  started_at: Instant | null;
  finished_at: Instant | null;
}

export interface ThreadState {
  working: boolean;
  turn: string | null;
  since: Instant | null;
  progress: string | null;
}

export interface Thread extends ThreadState {
  id: string;
  label: string;
  pending: number;
  voice?: { transcription: boolean; replies: boolean; max_seconds: number };
}

export interface Proposal {
  thread: string;
  number: number;
  rev: string;
  summary: string;
  tool: string;
  kind: 'write' | 'plan';
  read: ReadKind;
  message: string | null;
  created_at: Instant;
  expires_at: Instant;
  email?: unknown;
  hold?: string | null;
  undo_until?: Instant | null;
}

export interface Outcome {
  thread: string;
  done: { number: number; summary: string; note: string | null }[];
  failed: { number: number; summary: string; error: string }[];
  declined: number[];
  message: ChatMessage | null;
}

export interface Upload {
  name: string;
  mimetype: string;
  /** Base64, without the `data:` prefix. */
  data: string;
}

export const LINEUP_THREAD = 'lineup';

export function getChat(client: HubClient) {
  return client.request<{ thread: Thread; threads: Thread[] }>('/chat', { etag: false });
}

export function listMessages(client: HubClient, query: { before?: number; after?: number; limit?: number } = {}) {
  return client.request<{ messages: ChatMessage[]; before: number | null }>('/chat/messages', {
    query,
    etag: false,
  });
}

export function sendMessage(client: HubClient, body: { text: string; files?: Upload[]; reply_to?: string }, key = newIdempotencyKey()) {
  return client.request<{ message: ChatMessage; turn: Turn }>('/chat/messages', {
    method: 'POST',
    body: {
      text: body.text,
      ...(body.files?.length ? { files: body.files } : {}),
      ...(body.reply_to ? { reply_to: body.reply_to } : {}),
    },
    idempotencyKey: key,
    timeoutMs: 120_000,
  });
}

export function getTurn(client: HubClient, id: string) {
  return client.request<{ turn: Turn }>(`/chat/turns/${encodeURIComponent(id)}`, { etag: false });
}

export function cancelTurn(client: HubClient, id: string) {
  return client.request<{ turn: Turn }>(`/chat/turns/${encodeURIComponent(id)}/cancel`, {
    method: 'POST',
    idempotencyKey: false,
  });
}

export function listProposals(client: HubClient, thread = LINEUP_THREAD) {
  return client.request<{ proposals: Proposal[] }>('/chat/proposals', { query: { thread }, etag: false });
}

export type Decision = 'approve' | 'decline';

/**
 * One action of a decision. An email also names the digest of the card this app drew, which
 * the hub requires before it sends it (`409 card_unseen` otherwise).
 */
export interface Chosen {
  number: number;
  rev: string;
  email?: string;
}

/** Each action by number and rev, all or nothing (`409 proposal_changed` with `current`). */
export function decide(
  client: HubClient,
  decision: Decision,
  items: Chosen[],
  thread = LINEUP_THREAD,
  key = newIdempotencyKey(),
) {
  return client.request<{ outcome: Outcome }>(`/chat/proposals/${decision}`, {
    method: 'POST',
    body: { thread, items },
    idempotencyKey: key,
    timeoutMs: 90_000,
  });
}

export function answerChoice(client: HubClient, id: string, selected: string[]) {
  return client.request<{ turn: Turn }>(`/chat/choices/${encodeURIComponent(id)}`, {
    method: 'POST',
    body: { selected },
    idempotencyKey: false,
  });
}

export function chatFile(client: HubClient, sha256: string) {
  return client.blob(`/chat/files/${encodeURIComponent(sha256)}`);
}

// --- The event stream ----------------------------------------------------------------------

export type ChatEvent =
  | { event: 'message' | 'message_changed'; id: number | null; data: ChatMessage }
  | { event: 'turn'; id: null; data: Turn }
  | { event: 'state'; id: null; data: ThreadState }
  | { event: 'proposals'; id: null; data: { thread: string; proposals: Proposal[] } };

/**
 * Cuts a text/event-stream into events. Feed it chunks as they come; it keeps the part of
 * an event not received yet. Comments (`: keep-alive`) and unknown events are skipped.
 */
export function sseParser(onEvent: (event: ChatEvent) => void): (chunk: string) => void {
  let buffer = '';
  return (chunk: string) => {
    buffer += chunk.replace(/\r\n?/g, '\n');
    let end = buffer.indexOf('\n\n');
    while (end !== -1) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      end = buffer.indexOf('\n\n');
      let name = 'message';
      let id: number | null = null;
      const data: string[] = [];
      for (const line of block.split('\n')) {
        if (line.startsWith(':')) continue;
        const colon = line.indexOf(':');
        const field = colon === -1 ? line : line.slice(0, colon);
        const value = colon === -1 ? '' : line.slice(colon + 1).replace(/^ /, '');
        if (field === 'event') name = value;
        else if (field === 'id') id = Number.isFinite(Number(value)) ? Number(value) : null;
        else if (field === 'data') data.push(value);
      }
      if (!data.length) continue;
      if (!['message', 'message_changed', 'turn', 'state', 'proposals'].includes(name)) continue;
      try {
        onEvent({ event: name, id, data: JSON.parse(data.join('\n')) } as ChatEvent);
      } catch {
        // A malformed event is dropped; the next reconnect replays from the last id.
      }
    }
  };
}

export interface StreamOptions {
  getToken: () => string | null;
  after: number | null;
  signal: AbortSignal;
  onEvent: (event: ChatEvent) => void;
  fetch?: typeof fetch;
}

/** Reads the stream until the server closes it (it does every few minutes) or `signal` aborts. */
export async function readChatStream({ getToken, after, signal, onEvent, fetch: fetcher }: StreamOptions) {
  const token = getToken();
  if (!token) throw new HubError({ code: 'unauthorized', status: 401, detail: 'This device is not paired.' });
  const headers = new Headers({ Accept: 'text/event-stream', Authorization: `Bearer ${token}` });
  if (after !== null) headers.set('Last-Event-ID', String(after));
  const stepUp = currentStepUp();
  if (stepUp) headers.set(STEP_UP_HEADER, stepUp);
  const response = await (fetcher ?? fetch)(`${API_PREFIX}/chat/events`, {
    headers,
    signal,
    credentials: 'omit',
    cache: 'no-store',
  });
  if (!response.ok || !response.body) {
    const retry = Number(response.headers.get('Retry-After'));
    throw new HubError({
      code: response.status === 401 ? 'unauthorized' : response.status === 429 ? 'rate_limited' : 'unknown',
      status: response.status,
      detail: `HTTP ${response.status}`,
      retryAfter: Number.isFinite(retry) && retry > 0 ? retry : undefined,
    });
  }
  const feed = sseParser(onEvent);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    feed(decoder.decode(value, { stream: true }));
  }
}
