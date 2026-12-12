/**
 * Dev activity (docs/hub-api.md §7): `GET /dev`, a run's steps, a check's job, the writes to
 * the sync repo (§7.2) and the GitHub host actions (§7.3).
 */

import { queryOptions } from '@tanstack/react-query';
import { newIdempotencyKey, type HubClient, type HubResponse } from './client';
import type { Tone } from './overview';
import type { Host, Instant, LocalDay, Sources, Space } from './types';

export type PRStatus = 'open' | 'active' | 'merged' | 'completed' | 'closed' | 'abandoned' | (string & {});
export type WaitingCode =
  | 'conflict_fix'
  | 'ci_requeue'
  | 'ci_fix'
  | 'changes_from_us'
  | 'merge_first'
  | 'ci'
  | 'review'
  | 'review_then_ci_requeue'
  | 'merge'
  | 'merged'
  | 'completed'
  | 'closed'
  | 'abandoned'
  | (string & {});
export type CIState = 'none' | 'green' | 'running' | 'failed' | (string & {});
export type CheckState = 'passed' | 'failed' | 'broken' | 'expired' | 'skipped' | 'queued' | 'running' | (string & {});
export type VoteValue =
  | 'approved'
  | 'approved with suggestions'
  | 'waiting for author'
  | 'rejected'
  | 'changes requested'
  | (string & {});
export type ChangeKind = 'comment' | 'vote' | 'status' | 'conflict' | 'check' | 'ci_green' | (string & {});

export interface Check {
  name: string;
  state: CheckState;
  required: boolean;
  link: string | null;
  can_rerun: boolean;
}

export interface Vote {
  reviewer: string;
  vote: VoteValue;
}

/** One line of what changed. `excerpt` is someone else's text: plain, never markdown. */
export interface Change {
  kind: ChangeKind;
  text: string;
  author: string | null;
  bot: boolean;
  file: string | null;
  excerpt: string | null;
}

export interface Ack {
  until: LocalDay | null;
  note: string;
  at: Instant | null;
}

export interface Parked {
  at: Instant | null;
  why: string | null;
}

export interface PullRequest {
  id: string;
  space: Space;
  host: Host;
  url: string;
  repo: string;
  number: number;
  title: string;
  description: string;
  status: PRStatus;
  source: string;
  target: string;
  after: number | null;
  conflicts: boolean;
  waiting: string;
  waiting_code: WaitingCode;
  waiting_for: number | null;
  ci: string;
  ci_state: CIState;
  checks: Check[];
  votes: Vote[];
  changes: Change[];
  unread: number;
  note: string | null;
  auto: string | null;
  reviewed: boolean;
  parked: Parked | null;
  ack: Ack | null;
  attention: boolean;
  tone: Tone;
  can_merge: boolean;
  host_actions: boolean;
  updated: Instant | null;
  checked: Instant | null;
}

export interface ReviewRequest {
  id: string;
  space: Space;
  host: Host;
  url: string;
  repo: string;
  number: number;
  title: string;
  author: string;
  updated: Instant | null;
  host_actions: boolean;
}

export type BuildStatus =
  | 'queued'
  | 'running'
  | 'succeeded'
  | 'partially succeeded'
  | 'failed'
  | 'canceled'
  | (string & {});

export interface Build {
  id: string;
  space: Space;
  host: Host;
  url: string;
  repo: string;
  pipeline: string;
  number: string;
  branch: string;
  status: BuildStatus;
  requested_by: string;
  trigger: 'manual' | 'push' | (string & {});
  commit: string;
  queued: Instant | null;
  started: Instant | null;
  ended: Instant | null;
  stale: boolean;
  ack: Ack | null;
  attention: boolean;
  tone: Tone;
  has_steps: boolean;
}

export type StepState = 'succeeded' | 'issues' | 'failed' | 'canceled' | 'skipped' | 'running' | 'queued' | (string & {});

export interface BuildStep {
  name: string;
  job: string;
  state: StepState;
  errors: string[];
}

/** `GET /dev/builds/{id}`: the steps a computer kept, or those the hub reads on GitHub (`live`). */
export interface BuildDetail {
  build: Build;
  steps: BuildStep[];
  steps_available?: boolean;
  live?: boolean;
  ended?: boolean;
  fetched?: Instant;
  steps_error?: string;
}

export interface Issue {
  id: string;
  space: Space;
  url: string;
  owner: string;
  repo: string;
  number: number;
  title: string;
  author: string;
  state: 'open' | 'closed' | (string & {});
  reason: string;
  labels: string[];
  comments: number;
  changes: Change[];
  unread: number;
  updated: Instant | null;
  closed: Instant | null;
}

export interface RecentPR {
  id: string;
  space: Space;
  host: Host;
  url: string;
  repo: string;
  number: number;
  title: string;
  status: PRStatus;
  target: string;
  reviewed: boolean;
  ended: Instant | null;
}

export interface DevActivity {
  prs: PullRequest[];
  reviews: ReviewRequest[];
  builds: Build[];
  issues: Issue[];
  recent: RecentPR[];
  sources: Sources;
}

export type JobState = 'passed' | 'failed' | 'canceled' | 'skipped' | 'running' | 'queued' | (string & {});

export interface JobStep {
  number: number;
  name: string;
  state: JobState;
  started: Instant | null;
  completed: Instant | null;
}

/** `GET /dev/prs/{id}/checks/{name}`: a GitHub Actions job, its steps and its failed step's log. */
export interface CheckJob {
  check: Check;
  job: {
    id: number;
    name: string;
    state: JobState;
    status: string;
    conclusion: string | null;
    started: Instant | null;
    completed: Instant | null;
    url: string | null;
  };
  steps: JobStep[];
  failed_step: number | null;
  log: { step: number | null; text: string; lines: number; truncated: boolean } | null;
  log_error: string | null;
  fetched: Instant | null;
}

/** One hunk of a file's diff; each line keeps its mark (` `, `+`, `-` or `\`). */
export interface DiffHunk {
  index: number;
  old_start: number;
  old_lines: number;
  new_start: number;
  new_lines: number;
  section: string;
  lines: string[];
}

export interface ChangedFile {
  path: string;
  previous_path: string | null;
  status: string;
  additions: number;
  deletions: number;
  hunks: DiffHunk[];
  /** A binary file, or one GitHub gives no diff for. */
  no_patch: boolean;
  truncated: boolean;
}

/** `GET /dev/prs/{id}/files` (feature `dev_pr_files`): a GitHub PR's files at its head commit. */
export interface PullRequestFiles {
  head: string;
  base: string;
  files: ChangedFile[];
  changed_files: number;
  truncated: boolean;
  fetched: Instant | null;
}

const enc = encodeURIComponent;

// --- Reads ---------------------------------------------------------------------------------

export const DEV_KEY = ['dev'] as const;

export function getDev(client: HubClient): Promise<HubResponse<DevActivity>> {
  return client.send<DevActivity>('/dev');
}

export function devQuery(client: HubClient) {
  return queryOptions({
    queryKey: DEV_KEY,
    queryFn: () => getDev(client),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
}

/** How often an open GitHub run still going is read again: the hub keeps a read 10 s. */
export const LIVE_RUN_POLL_MS = 15_000;

/** Whether a GitHub run's steps may still change: the hub reads them live until it ended. */
export function runStepsMove(detail: BuildDetail | undefined): boolean {
  if (!detail || detail.build.host !== 'github') return false;
  if (detail.live) return detail.ended !== true;
  return detail.build.status === 'queued' || detail.build.status === 'running';
}

export function buildQuery(client: HubClient, id: string) {
  return queryOptions({
    queryKey: ['dev', 'build', id] as const,
    queryFn: () => client.request<BuildDetail>(`/dev/builds/${enc(id)}`),
    staleTime: 10_000,
    refetchInterval: (query) => (runStepsMove(query.state.data) ? LIVE_RUN_POLL_MS : false),
  });
}

export function checkJobQuery(client: HubClient, prId: string, name: string, state: string) {
  return queryOptions({
    // The check's state is in the key: the job is read again once a rerun changes it.
    queryKey: ['dev', 'check', prId, name, state] as const,
    queryFn: () => client.request<CheckJob>(`/dev/prs/${enc(prId)}/checks/${enc(name)}`),
    staleTime: 20_000,
  });
}

export function prFilesQuery(client: HubClient, prId: string, updated: string) {
  return queryOptions({
    // The PR's `updated` is in the key: a push reads its files again.
    queryKey: ['dev', 'files', prId, updated] as const,
    queryFn: () => client.request<PullRequestFiles>(`/dev/prs/${enc(prId)}/files`),
    staleTime: 60_000,
  });
}

// --- Writes to the sync repo (§7.2) ----------------------------------------------------------

export interface AckBody {
  until?: LocalDay;
  note?: string;
  remind?: { on: string };
}

type PRAnswer = { pr: PullRequest };
type BuildAnswer = { build: Build };
type IssueAnswer = { issue: Issue };

export function markPullRequestRead(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/prs/${enc(id)}/read`, { method: 'POST', idempotencyKey: key });
}

export function acknowledgePullRequest(client: HubClient, id: string, body: AckBody, key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/prs/${enc(id)}/ack`, { method: 'PUT', body, idempotencyKey: key });
}

export function unacknowledgePullRequest(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/prs/${enc(id)}/ack`, { method: 'DELETE', idempotencyKey: key });
}

export function acknowledgeRepo(client: HubClient, repo: string, host: Host, key = newIdempotencyKey()) {
  return client.request<{ prs: PullRequest[] }>('/dev/prs/ack-all', {
    method: 'POST',
    body: { repo, host },
    idempotencyKey: key,
  });
}

export function parkPullRequest(client: HubClient, id: string, why: string | null, key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/prs/${enc(id)}/park`, {
    method: 'PUT',
    body: why ? { why } : {},
    idempotencyKey: key,
  });
}

export function unparkPullRequest(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/prs/${enc(id)}/park`, { method: 'DELETE', idempotencyKey: key });
}

export function stopWatchingPullRequest(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<void>(`/dev/prs/${enc(id)}`, { method: 'DELETE', idempotencyKey: key });
}

export function trackReview(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/reviews/${enc(id)}/track`, { method: 'POST', idempotencyKey: key });
}

export function acknowledgeBuild(client: HubClient, id: string, note: string | null, key = newIdempotencyKey()) {
  return client.request<BuildAnswer>(`/dev/builds/${enc(id)}/ack`, {
    method: 'PUT',
    body: note ? { note } : {},
    idempotencyKey: key,
  });
}

export function unacknowledgeBuild(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<BuildAnswer>(`/dev/builds/${enc(id)}/ack`, { method: 'DELETE', idempotencyKey: key });
}

export function markIssueRead(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<IssueAnswer>(`/dev/issues/${enc(id)}/read`, { method: 'POST', idempotencyKey: key });
}

export function dismissIssue(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<void>(`/dev/issues/${enc(id)}`, { method: 'DELETE', idempotencyKey: key });
}

/** The ids of `POST /dev/news/read`, as the overview's items give them; a kind may be left out. */
export interface NewsReadBody {
  prs?: string[];
  issues?: string[];
  builds?: string[];
}

export interface NewsReadAnswer {
  prs: PullRequest[];
  issues: Issue[];
  builds: Build[];
}

/** The server reads at most this many ids of each kind in one request. */
export const NEWS_READ_LIMIT = 100;

/**
 * "Tout marquer lu": reads the PRs and issues and acks the runs named, in one write. Answers
 * what it read; an unknown id is skipped.
 */
export function markNewsRead(client: HubClient, body: NewsReadBody, key = newIdempotencyKey()) {
  const sent: NewsReadBody = {};
  for (const kind of ['prs', 'issues', 'builds'] as const) {
    const ids = body[kind];
    if (ids && ids.length > 0) sent[kind] = ids;
  }
  return client.request<NewsReadAnswer>('/dev/news/read', { method: 'POST', body: sent, idempotencyKey: key });
}

/** The ids cut into bodies of at most `NEWS_READ_LIMIT` of each kind. */
export function newsReadBatches(ids: { prs: string[]; issues: string[]; builds: string[] }): NewsReadBody[] {
  const count = Math.max(ids.prs.length, ids.issues.length, ids.builds.length);
  const batches: NewsReadBody[] = [];
  for (let start = 0; start < count; start += NEWS_READ_LIMIT) {
    const slice = (list: string[]) => list.slice(start, start + NEWS_READ_LIMIT);
    batches.push({ prs: slice(ids.prs), issues: slice(ids.issues), builds: slice(ids.builds) });
  }
  return batches;
}

/** `repo` is `owner/name`. */
export function dismissIssuesOfRepo(client: HubClient, repo: string, key = newIdempotencyKey()) {
  return client.request<void>('/dev/issues', { method: 'DELETE', query: { repo }, idempotencyKey: key });
}

// --- Host actions (§7.3, GitHub only) -------------------------------------------------------

/** Takes a PR id or a review request id. */
export function approvePullRequest(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/prs/${enc(id)}/approve`, { method: 'POST', idempotencyKey: key });
}

export function mergePullRequest(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/prs/${enc(id)}/merge`, { method: 'POST', body: {}, idempotencyKey: key });
}

export function rerunCheck(client: HubClient, id: string, name: string, key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/prs/${enc(id)}/checks/rerun`, {
    method: 'POST',
    body: { name },
    idempotencyKey: key,
  });
}

export function rerunBuild(client: HubClient, id: string, key = newIdempotencyKey()) {
  return client.request<BuildAnswer>(`/dev/builds/${enc(id)}/rerun`, { method: 'POST', idempotencyKey: key });
}

// --- A GitHub PR's conversation and its actions (§7.4, feature `dev_pr_actions`) ------------

export const REACTIONS = ['+1', '-1', 'laugh', 'confused', 'heart', 'hooray', 'rocket', 'eyes'] as const;
export type Reaction = (typeof REACTIONS)[number];

export interface PrComment {
  id: string;
  kind: 'issue' | 'review';
  author: string;
  bot: boolean;
  text: string;
  at: Instant | null;
  url: string | null;
  file: string | null;
  line: number | null;
  start_line: number | null;
  side: 'LEFT' | 'RIGHT' | null;
  reply_to: string | null;
  outdated: boolean;
  reactions: Partial<Record<string, number>>;
}

export interface Conversation {
  head: string;
  state: 'open' | 'closed' | 'merged';
  draft: boolean;
  author: string;
  me: string | null;
  can_act: boolean;
  comments: PrComment[];
  truncated: boolean;
  fetched: Instant | null;
}

export function conversationQuery(client: HubClient, prId: string, updated: string) {
  return queryOptions({
    queryKey: ['dev', 'conversation', prId, updated] as const,
    queryFn: () => client.request<Conversation>(`/dev/prs/${enc(prId)}/conversation`),
    staleTime: 15_000,
  });
}

export interface CommentBody {
  head: string;
  text: string;
  reply_to?: string;
  path?: string;
  line?: number;
  side?: 'LEFT' | 'RIGHT';
}

export function postComment(client: HubClient, id: string, body: CommentBody, key = newIdempotencyKey()) {
  return client.request<{ comment: PrComment | null }>(`/dev/prs/${enc(id)}/comments`, { method: 'POST', body, idempotencyKey: key });
}

export function postReaction(client: HubClient, id: string, head: string, on: string, content: Reaction, key = newIdempotencyKey()) {
  return client.request<{ reaction: { on: string; content: Reaction } }>(`/dev/prs/${enc(id)}/reactions`, {
    method: 'POST',
    body: { head, on, content },
    idempotencyKey: key,
  });
}

export function setDraft(client: HubClient, id: string, head: string, draft: boolean, key = newIdempotencyKey()) {
  return client.request<PRAnswer & { draft: boolean }>(`/dev/prs/${enc(id)}/ready`, {
    method: 'POST',
    body: { head, draft },
    idempotencyKey: key,
  });
}

// --- Deployments waiting for a review (§7.5, feature `dev_deployments`) ---------------------

export interface DeploymentEnvironment {
  id: number;
  name: string;
  url: string | null;
  can_approve: boolean;
  wait_timer: number;
  reviewers: string[];
}

export interface Deployment {
  id: string;
  space: Space;
  url: string;
  owner: string;
  repo: string;
  run: number;
  workflow: string;
  number: number | null;
  branch: string | null;
  commit: string;
  head: string;
  actor: string | null;
  event: string | null;
  created: Instant | null;
  can_approve: boolean;
  environments: DeploymentEnvironment[];
}

export interface Deployments {
  deployments: Deployment[];
  can_act: boolean;
  repos: number;
  errors: string[];
  fetched: Instant | null;
}

export function deploymentsQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['dev', 'deployments'] as const,
    queryFn: () => client.request<Deployments>('/dev/deployments'),
    staleTime: 30_000,
  });
}

export function reviewDeployment(
  client: HubClient,
  id: string,
  body: { head: string; state: 'approved' | 'rejected'; comment: string; environments?: number[] },
  key = newIdempotencyKey(),
) {
  return client.request<{ state: string; environments: number[] }>(`/dev/deployments/${enc(id)}/review`, {
    method: 'POST',
    body,
    idempotencyKey: key,
  });
}

export function setPrState(client: HubClient, id: string, head: string, state: 'open' | 'closed', key = newIdempotencyKey()) {
  return client.request<PRAnswer>(`/dev/prs/${enc(id)}/state`, { method: 'POST', body: { head, state }, idempotencyKey: key });
}
