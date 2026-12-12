/**
 * One stream's messages (a session's main stream or a sub-agent's), read by fixed pages from
 * where the reading starts (DESIGN §6.7, the native `TranscriptModel`). The loaded window is
 * always one run of consecutive indexes: earlier and later pages join it at its edges, and a
 * jump to a message outside it replaces it. Find reads the rest of the stream, 500 messages a
 * request, so it covers the whole session.
 */

import type { QueryClient } from '@tanstack/react-query';
import type { HubClient } from '../../api/client';
import { HubError, isHubError } from '../../api/errors';
import {
  getMessages,
  getMessagesPage,
  pageOf,
  WHOLE_STREAM_PAGE_SIZE,
  type Message,
  type MessagesPage,
} from '../../api/sessions';

export interface TranscriptTarget {
  sessionId: string;
  stream: string;
  /** The message it opens at (a search hit, `?m=`). */
  message: number | null;
}

export type Coverage = 'part' | 'loading' | 'whole' | 'failed';

export interface TranscriptState {
  phase: 'loading' | 'loaded' | 'failed';
  error: HubError | null;
  messages: Message[];
  total: number;
  loadingEarlier: boolean;
  loadingLater: boolean;
  failedTop: boolean;
  failedBottom: boolean;
  coverage: Coverage;
}

const INITIAL: TranscriptState = {
  phase: 'loading',
  error: null,
  messages: [],
  total: 0,
  loadingEarlier: false,
  loadingLater: false,
  failedTop: false,
  failedBottom: false,
  coverage: 'part',
};

/**
 * Adds a page to the window when it overlaps or touches it; `null` when it lies apart. Pages
 * next to the window are joined without a copy of every message by index.
 */
export function mergePage(messages: readonly Message[], page: readonly Message[]): Message[] | null {
  if (page.length === 0) return [...messages];
  if (messages.length === 0) return [...page];
  const first = messages[0]!.index;
  const last = messages[messages.length - 1]!.index;
  const pageFirst = page[0]!.index;
  const pageLast = page[page.length - 1]!.index;
  if (pageFirst > last + 1 || pageLast < first - 1) return null;
  if (pageFirst === last + 1) return messages.concat(page);
  if (pageLast === first - 1) return page.concat(messages);
  const byIndex = new Map<number, Message>();
  for (const message of messages) byIndex.set(message.index, message);
  for (const message of page) byIndex.set(message.index, message);
  return [...byIndex.values()].sort((a, b) => a.index - b.index);
}

export class TranscriptLoader {
  private state: TranscriptState = { ...INITIAL };
  private readonly listeners = new Set<() => void>();
  private readonly controller = new AbortController();
  private wholeRead: Promise<void> | null = null;
  private started = false;

  constructor(
    private readonly client: HubClient,
    private readonly queries: QueryClient,
    readonly target: TranscriptTarget,
  ) {}

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  getSnapshot = () => this.state;

  get firstIndex(): number | null {
    return this.state.messages[0]?.index ?? null;
  }

  get lastIndex(): number | null {
    const messages = this.state.messages;
    return messages.length > 0 ? messages[messages.length - 1]!.index : null;
  }

  get hasEarlier(): boolean {
    return (this.firstIndex ?? 0) > 0;
  }

  get hasLater(): boolean {
    return (this.lastIndex ?? -1) < this.state.total - 1;
  }

  dispose(): void {
    this.controller.abort();
    this.listeners.clear();
  }

  private get disposed(): boolean {
    return this.controller.signal.aborted;
  }

  private set(patch: Partial<TranscriptState>): void {
    if (this.disposed) return;
    this.state = { ...this.state, ...patch };
    if (patch.messages || patch.total !== undefined) this.state.coverage = this.coverageNow();
    for (const listener of this.listeners) listener();
  }

  private coverageNow(): Coverage {
    const whole = !this.hasEarlier && !this.hasLater && this.state.phase === 'loaded';
    if (whole) return 'whole';
    return this.state.coverage === 'whole' ? 'part' : this.state.coverage;
  }

  /** A page on its fixed bounds, kept by the query cache so a return reads it at once. */
  private page(page: number): Promise<MessagesPage> {
    const { sessionId, stream } = this.target;
    return this.queries.fetchQuery({
      queryKey: ['sessions', 'messages', sessionId, stream, page],
      queryFn: ({ signal }) => getMessagesPage(this.client, sessionId, stream, page, signal),
      staleTime: 30_000,
    });
  }

  /** The first read, once: the page holding the message it opens at, else the first page. */
  async start(): Promise<void> {
    if (this.started) return;
    this.started = true;
    await this.load();
  }

  async load(): Promise<void> {
    this.set({ phase: 'loading', error: null });
    try {
      const page = await this.page(pageOf(this.target.message ?? 0));
      this.set({
        phase: 'loaded',
        messages: page.messages.slice(),
        total: Math.max(page.total, (page.last_index ?? -1) + 1),
      });
    } catch (error) {
      if (this.disposed) return;
      this.set({ phase: 'failed', error: asHubError(error) });
    }
  }

  retry(): Promise<void> {
    this.state = { ...INITIAL };
    return this.load();
  }

  private join(page: MessagesPage): boolean {
    const merged = mergePage(this.state.messages, page.messages);
    if (!merged) return false;
    const last = merged.length > 0 ? merged[merged.length - 1]!.index : -1;
    this.set({ messages: merged, total: Math.max(page.total, last + 1) });
    return true;
  }

  async loadEarlier(): Promise<void> {
    const first = this.firstIndex;
    if (!this.hasEarlier || this.state.loadingEarlier || first === null) return;
    this.set({ loadingEarlier: true });
    try {
      const page = await this.page(pageOf(first - 1));
      this.join(page);
      this.set({ loadingEarlier: false, failedTop: false });
    } catch {
      this.set({ loadingEarlier: false, failedTop: true });
    }
  }

  async loadLater(): Promise<void> {
    const last = this.lastIndex;
    if (!this.hasLater || this.state.loadingLater || last === null) return;
    this.set({ loadingLater: true });
    try {
      const page = await this.page(pageOf(last + 1));
      this.join(page);
      this.set({ loadingLater: false, failedBottom: false });
    } catch {
      this.set({ loadingLater: false, failedBottom: true });
    }
  }

  /** Brings a message into the window: its page joins it when it touches, else replaces it. */
  async reveal(index: number): Promise<boolean> {
    if (this.state.messages.some((message) => message.index === index)) return true;
    try {
      const page = await this.page(pageOf(index));
      if (!this.join(page)) {
        this.set({
          messages: page.messages.slice(),
          total: Math.max(page.total, (page.last_index ?? -1) + 1),
          failedTop: false,
          failedBottom: false,
        });
      }
      return this.state.messages.some((message) => message.index === index);
    } catch {
      return false;
    }
  }

  /** Reads the last page again: a running session grows. */
  async refreshTail(): Promise<void> {
    const last = this.lastIndex;
    if (last === null && this.state.phase !== 'loaded') return;
    const { sessionId, stream } = this.target;
    const page = last === null ? 0 : pageOf(last);
    await this.queries.invalidateQueries({ queryKey: ['sessions', 'messages', sessionId, stream, page] });
    try {
      const answer = await this.page(page);
      // A session started from the app is listed before its first message arrives.
      if (last === null) {
        if (answer.messages.length > 0) this.set({ messages: answer.messages.slice(), total: Math.max(answer.total, (answer.last_index ?? -1) + 1) });
      } else this.join(answer);
    } catch {
      // The tail stays as it was; the next refresh tries again.
    }
  }

  /** Find covers the whole stream: the rest of it is read, 500 messages a request. */
  loadWholeStream(): Promise<void> {
    if (this.wholeRead) return this.wholeRead;
    if (this.state.phase !== 'loaded' || this.state.coverage === 'whole') return Promise.resolve();
    this.wholeRead = this.readWholeStream().finally(() => {
      this.wholeRead = null;
    });
    return this.wholeRead;
  }

  private async readWholeStream(): Promise<void> {
    this.set({ coverage: 'loading' });
    const { sessionId, stream } = this.target;
    const signal = this.controller.signal;
    try {
      while (this.hasEarlier && this.firstIndex !== null) {
        const page = await getMessages(this.client, sessionId, {
          stream,
          anchor: { before: this.firstIndex },
          limit: WHOLE_STREAM_PAGE_SIZE,
          signal,
        });
        if (page.messages.length === 0 || !this.join(page)) break;
      }
      while (this.hasLater && this.lastIndex !== null) {
        const page = await getMessages(this.client, sessionId, {
          stream,
          anchor: { after: this.lastIndex },
          limit: WHOLE_STREAM_PAGE_SIZE,
          signal,
        });
        if (page.messages.length === 0 || !this.join(page)) break;
      }
      this.set({ coverage: this.hasEarlier || this.hasLater ? 'failed' : 'whole' });
    } catch {
      this.set({ coverage: 'failed' });
    }
  }
}

function asHubError(error: unknown): HubError {
  if (isHubError(error)) return error;
  return new HubError({ code: 'unknown', status: 0, detail: String(error) });
}
