/**
 * "Envoyer à la session" (docs/hub-api.md §8.4): the server's message about a failed CI run, a
 * review comment or a conflict (`POST /sessions/remote/draft`, which writes nothing), and the
 * user's own tap that queues it for the pull request's session (`POST /sessions/remote/send`)
 * or for a new one on its branch (`POST /sessions/remote/start`). Only the fields this flow
 * reads are typed.
 */

import { aboutStore } from '../shared/assistant';
import { newIdempotencyKey, type HubClient } from './client';
import { HubError } from './errors';
import type { SessionSummary } from './overview';

export type DraftAboutKind = 'pr' | 'build';
export type FeedbackTopic = 'ci' | 'comment' | 'conflict';

export interface SessionDraftRequest {
  about: { kind: DraftAboutKind; id: string };
  topic: FeedbackTopic;
  /** `ci` on a PR: the check's `name` as `GET /dev` serves it; the first failed one when absent. */
  check?: string;
  /** `comment`: the change's `text` exactly as `GET /dev` served it. */
  comment?: string;
}

export interface SessionStart {
  machine: string;
  repo: string;
  branch: string | null;
}

export type NoTargetReason = 'no_computer' | 'no_folder' | 'no_branch';

export interface SessionDraft {
  topic: FeedbackTopic;
  text: string;
  repo: string | null;
  branch: string | null;
  session: SessionSummary | null;
  start: SessionStart | null;
  /** Why neither a session nor a start is offered; an unknown value reads as `no_computer`. */
  reason: string | null;
  can_send: boolean;
  refusal: string | null;
}

/** The part of a queued `Command` (§8.4) this flow shows. */
export interface QueuedCommand {
  id: string;
  machine: string;
  kind: 'send' | 'start';
  session_id: string;
  state: string;
  held?: string | null;
}

/** The server can say what a PR or a run tells its session: a newer server lists it. */
export function offersSessionFeedback(): boolean {
  const features = aboutStore.get().features;
  return features !== undefined && ['dev', 'sessions_remote', 'dev_to_session'].every((name) => features.includes(name));
}

export function draftSessionMessage(client: HubClient, request: SessionDraftRequest) {
  return client.request<SessionDraft>('/sessions/remote/draft', { method: 'POST', body: request, idempotencyKey: false });
}

export function sendToSession(client: HubClient, sessionId: string, text: string, key = newIdempotencyKey()) {
  return client.request<{ command: QueuedCommand }>('/sessions/remote/send', {
    method: 'POST',
    body: { session_id: sessionId, text },
    idempotencyKey: key,
  });
}

export function startSession(client: HubClient, start: SessionStart, text: string, key = newIdempotencyKey()) {
  return client.request<{ command: QueuedCommand }>('/sessions/remote/start', {
    method: 'POST',
    body: { machine: start.machine, repo: start.repo, ...(start.branch ? { branch: start.branch } : {}), text },
    idempotencyKey: key,
  });
}

/** The server's own code, kept when the client does not know it (`remote_off`, `nothing_to_send`). */
export function serverCode(error: unknown): string | null {
  if (!(error instanceof HubError)) return null;
  const raw = error.body?.code;
  return typeof raw === 'string' ? raw : error.code;
}
