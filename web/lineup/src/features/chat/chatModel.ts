/** What the chat screen shows, from what the hub sent: pure functions, tested alone. */

import type { CardItem, ChatMessage, ReadKind } from '../../api/chat';
import { locale } from '../../shared/i18n';
import { chatCopy } from './copy';

export const MAX_FILES = 4;
export const FILE_BYTES = 10 * 1024 * 1024;
export const FILES_BYTES = 15 * 1024 * 1024;

/** The thread with `incoming` added or replacing the same ids, in the server's order. */
export function merge(messages: ChatMessage[], incoming: ChatMessage[]): ChatMessage[] {
  if (!incoming.length) return messages;
  const byId = new Map(messages.map((m) => [m.id, m]));
  for (const message of incoming) byId.set(message.id, message);
  return [...byId.values()].sort((a, b) => a.seq - b.seq);
}

export function lastSeq(messages: ChatMessage[]): number | null {
  return messages.length ? messages[messages.length - 1]!.seq : null;
}

/** What the assistant wrote after the message `seen`, its progress lines left out. */
export function unreadAfter(messages: ChatMessage[], seen: number | null): number {
  if (seen === null) return 0;
  return messages.filter((m) => m.seq > seen && m.role !== 'user' && m.kind !== 'progress').length;
}

/** One entry of the list: a message, or the progress lines of a turn folded together. */
export type Entry =
  | { kind: 'message'; message: ChatMessage; first: boolean }
  | { kind: 'steps'; id: string; steps: ChatMessage[]; live: boolean };

/**
 * Progress lines stay visible while their turn runs; once the turn wrote anything else they
 * fold into one "n steps" line. `first` marks where a speaker starts a run of messages.
 */
export function entries(messages: ChatMessage[], runningTurn: string | null): Entry[] {
  const answered = new Set(
    messages.filter((m) => m.kind !== 'progress' && m.role === 'assistant' && m.turn).map((m) => m.turn),
  );
  const out: Entry[] = [];
  let previous: ChatMessage | null = null;
  for (const message of messages) {
    if (message.kind === 'progress') {
      const last = out[out.length - 1];
      const live = message.turn === runningTurn && !answered.has(message.turn);
      if (last?.kind === 'steps' && last.steps[0]!.turn === message.turn) last.steps.push(message);
      else out.push({ kind: 'steps', id: `steps-${message.id}`, steps: [message], live });
      continue;
    }
    const first = !previous || previous.role !== message.role || message.kind === 'notice';
    out.push({ kind: 'message', message, first });
    previous = message;
  }
  return out;
}

export const pendingItems = (items: CardItem[]) => items.filter((i) => i.status === 'pending');

/** The strongest warning a card needs: what its pending actions' requests had read. */
export function cardRead(items: CardItem[]): ReadKind {
  const reads = pendingItems(items).map((i) => i.read);
  if (reads.includes('hostile')) return 'hostile';
  return reads.includes('others') ? 'others' : 'none';
}

/**
 * What is ticked when a card appears: every pending action, except after a hostile read,
 * where the user ticks each one themself.
 */
export function defaultSelection(items: CardItem[]): Set<number> {
  if (cardRead(items) === 'hostile') return new Set();
  return new Set(pendingItems(items).map((i) => i.number));
}

export function statusWord(status: CardItem['status']): string {
  return chatCopy.card.status[status];
}

export function size(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} ${chatCopy.sizes.kb}`;
  const megabytes = new Intl.NumberFormat(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(
    bytes / (1024 * 1024),
  );
  return `${megabytes} ${chatCopy.sizes.mb}`;
}

const OFFICE_KINDS: Record<string, string> = {
  'vnd.openxmlformats-officedocument.wordprocessingml.document': 'DOCX',
  'vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'XLSX',
  'vnd.openxmlformats-officedocument.presentationml.presentation': 'PPTX',
  msword: 'DOC',
  'vnd.ms-excel': 'XLS',
  'vnd.oasis.opendocument.text': 'ODT',
  plain: 'TXT',
};

/** A file's kind from its MIME type: "PDF", "JPEG", "DOCX"; the raw type when it reads no better. */
export function fileKind(type: string): string {
  const subtype = type.split(';')[0]!.trim().toLowerCase().split('/')[1];
  if (!subtype) return type;
  if (OFFICE_KINDS[subtype]) return OFFICE_KINDS[subtype];
  const short = subtype.replace(/^x-/, '').replace(/\+.*$/, '');
  return /^[a-z0-9.-]{1,10}$/.test(short) ? short.toUpperCase() : type;
}

/** Why these files cannot go with one message, or null. */
export function filesProblem(files: { name: string; size: number }[]): string | null {
  if (files.length > MAX_FILES) return chatCopy.composer.tooMany;
  const big = files.find((f) => f.size > FILE_BYTES);
  if (big) return chatCopy.composer.tooBig(big.name);
  if (files.reduce((sum, f) => sum + f.size, 0) > FILES_BYTES) return chatCopy.composer.tooMuch;
  return null;
}

/** `m:ss` for a recording or a voice note. */
export function clockOf(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

/** The base64 of a file, for an upload (§20.3). */
export async function base64Of(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  return btoa(binary);
}
