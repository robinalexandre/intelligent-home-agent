/** `GET /overview` (docs/hub-api.md §5): what Aujourd'hui and the sidebar counts need. */

import { queryOptions } from '@tanstack/react-query';
import type { HubClient, HubResponse } from './client';
import type { WorkoutSchedule } from './guides';
import type { Host, Instant, LocalDay, LocalMoment, Scope, Sources, Space } from './types';

export type AttentionKind = 'pr' | 'review' | 'build' | 'issue' | 'reminder' | 'handoff' | 'task';
export type Tone = 'attention' | 'pending' | 'ok' | 'quiet';

/**
 * `reason` values the server emits today; an unknown one renders with no phrase, so a newer
 * server never breaks the row.
 */
export type AttentionReason =
  | 'conflict_fix'
  | 'ci_requeue'
  | 'ci_fix'
  | 'changes_from_us'
  | 'unread_comment'
  | 'run_failed'
  | 'review_requested'
  | 'due'
  | 'needs_you'
  | 'failed'
  | 'open_elsewhere'
  | 'running'
  | 'voted'
  | 'ci_green'
  | 'commented'
  | 'run_done'
  | 'merged'
  | 'closed'
  | 'updated'
  | 'estimated'
  | 'merge'
  | (string & {});

export interface AttentionItem {
  kind: AttentionKind | (string & {});
  id: string;
  space: Space;
  title: string;
  ref: string | null;
  reason: AttentionReason;
  severity: number;
  tone: Tone;
  host: Host | null;
  at: Instant | null;
  unread: boolean;
}

/** A reminder as `/reminders` and the overview's `today.reminders_later` give it (§6.1). */
export interface Reminder {
  id: string;
  rev: string;
  space: Space;
  state: string;
  title: string;
  on: LocalMoment | null;
  until: LocalDay | null;
  every: string | null;
  times: string[] | null;
  next: LocalMoment | null;
  done: string | null;
  closed: string | null;
  group: string | null;
  where: string | null;
  machine: string | null;
  editable: boolean;
  details: string;
}

/** An assistant's task (§6.3). */
export interface AssistantTask {
  id: string;
  rev: string;
  space: Space;
  agent: string;
  state: string;
  title: string;
  on: LocalMoment | null;
  until: LocalDay | null;
  every: string | null;
  times: string[] | null;
  next: LocalMoment | null;
  done: string | null;
  digest: boolean;
  digest_of: number | null;
  folded_into: string | null;
  closed: string | null;
  details: string;
}

export interface MealsToday {
  date: LocalDay;
  meals: number;
  protein_g: number;
  kcal: number;
  targets: { protein_g: [number, number]; kcal: [number, number] };
}

export interface LastWorkout {
  log_id: string;
  day: LocalDay | null;
  guide_title: string;
  session: string;
}

/** A session as the list and the overview give it (§8.3). */
export interface SessionSummary {
  id: string;
  space: Space;
  kind: string;
  machine: string;
  repo: string | null;
  worktree: string | null;
  branch: string | null;
  title: string | null;
  last_prompt: string | null;
  entrypoint: string | null;
  version: string | null;
  started_at: Instant | null;
  last_at: Instant | null;
  messages: number;
  prompts: number;
  prs: { repo: string; number: number; url: string }[];
  open: boolean;
  /** Where the session stands, as its computer reports it (a coder); null otherwise. */
  state?: SessionState | null;
  agents: number;
}

export type SessionState = 'running' | 'waiting' | 'silent' | 'cut';

export interface Overview {
  space: Scope;
  generated_at: Instant;
  counts: { attention: number; pro_attention: number; perso_attention: number };
  attention: AttentionItem[];
  running: AttentionItem[];
  news: AttentionItem[];
  since_yesterday: AttentionItem[];
  ready: AttentionItem[];
  today: {
    reminders_later: Reminder[];
    tasks: AssistantTask[];
    meals: MealsToday | null;
    last_workout: LastWorkout | null;
    /**
     * The planned sessions; absent on an older server, where the next session is always offered.
     * Null without guides or outside Perso.
     */
    workout_schedule?: WorkoutSchedule | null;
  };
  recent_sessions: SessionSummary[];
  sources: Sources;
}

export function getOverview(client: HubClient, scope: Scope = 'all'): Promise<HubResponse<Overview>> {
  return client.send<Overview>('/overview', { query: { space: scope } });
}

/**
 * The overview of every space, fetched once: the scope filters it on the client, so the
 * picker switches at once and the sidebar counts both spaces.
 */
export function overviewQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['overview'] as const,
    queryFn: () => getOverview(client, 'all'),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
}
