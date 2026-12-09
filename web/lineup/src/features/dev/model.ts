/**
 * How dev items read on screen (DESIGN §4.2, §6.2 to §6.4), as the native app's
 * `DevDisplay.swift`, `DevCopy.swift` and `DevRows.swift` tell them: status, section, waiting
 * phrase, CI summary, change lines, the actions a state offers.
 */

import type {
  Build,
  Change,
  Check,
  CheckState,
  DevActivity,
  Issue,
  PullRequest,
  RecentPR,
  ReviewRequest,
  Vote,
} from '../../api/dev';
import type { Host, SourceFreshness } from '../../api/types';
import type { ContextPart, ItemStatus } from '../../design/components';
import type { Freshness } from '../../shared/freshness';
import { level } from '../../shared/freshness';
import { parseInstant, parseMoment, shortDate } from '../../shared/format';
import { devCopy, formatDuration } from './copy';

/** A detail marks its item read this long after it shows (DESIGN §6.3). */
export const READ_AFTER_MS = 1500;

export const ATTENTION_CODES =new Set(['conflict_fix', 'ci_requeue', 'ci_fix', 'changes_from_us']);
const FINAL = new Set(['merged', 'completed', 'closed', 'abandoned']);

export function isFinal(status: string): boolean {
  return FINAL.has(status);
}

export function isMerged(status: string): boolean {
  return status === 'merged' || status === 'completed';
}

export const isAdo = (item: { host: Host }) => item.host === 'ado';

export function prRef(item: { repo: string; number: number }): string {
  return `${item.repo} #${item.number}`;
}

export function issueRef(issue: Issue): string {
  return `${issue.owner}/${issue.repo}#${issue.number}`;
}

export function runTitle(run: Build): string {
  return `${run.pipeline} ${run.number}`;
}

/** The tone a waiting code has before parks, acks and reviews quiet it down. */
function codeTone(code: string): 'attention' | 'pending' | 'ok' | 'quiet' {
  if (ATTENTION_CODES.has(code)) return 'attention';
  if (code === 'ci') return 'pending';
  if (code === 'merge') return 'ok';
  return 'quiet';
}

function toneStatus(tone: string, pr: PullRequest): ItemStatus {
  switch (tone) {
    case 'attention':
      return 'attention';
    case 'ok':
      return 'ready';
    case 'pending':
      return pr.ci_state === 'running' || pr.waiting_code === 'ci' ? 'running' : 'waiting';
    default:
      return 'quiet';
  }
}

export function prStatus(pr: PullRequest): ItemStatus {
  if (pr.parked) return 'parked';
  if (pr.ack && !pr.attention) return 'acknowledged';
  if (isFinal(pr.status)) return 'quiet';
  return toneStatus(pr.tone, pr);
}

/** "CI à réparer", "Attend la fusion de #398"; the server's English words for an unknown code. */
export function waitingPhrase(pr: PullRequest): string {
  const copy = devCopy.waiting;
  if (pr.waiting_code === 'merge_first') {
    const number = pr.waiting_for ?? pr.after;
    return number !== null ? copy.mergeFirst(number) : copy.mergeFirstUnknown;
  }
  const phrases: Record<string, string> = {
    conflict_fix: copy.conflict_fix,
    ci_requeue: copy.ci_requeue,
    ci_fix: copy.ci_fix,
    changes_from_us: copy.changes_from_us,
    ci: copy.ci,
    review: copy.review,
    review_then_ci_requeue: copy.review_then_ci_requeue,
    merge: copy.merge,
    merged: copy.merged,
    completed: copy.merged,
    closed: copy.closed,
    abandoned: copy.abandoned,
  };
  return phrases[pr.waiting_code] ?? pr.waiting;
}

export function statusWordOf(status: string): string {
  if (isMerged(status)) return devCopy.waiting.merged;
  if (status === 'abandoned') return devCopy.waiting.abandoned;
  if (status === 'closed') return devCopy.waiting.closed;
  return devCopy.prOpen;
}

export const isHumanComment = (change: Change) => change.kind === 'comment' && !change.bot;

/**
 * What the PR needs from the user when its waiting phrase does not say it: a conflict, or a
 * person's unread comment ("Commentaire de Jane Doe").
 */
export function attentionReason(pr: PullRequest): string | null {
  if (!pr.attention || ATTENTION_CODES.has(pr.waiting_code)) return null;
  if (pr.conflicts) return devCopy.waiting.conflict_fix;
  const comment = pr.unread > 0 ? pr.changes.find(isHumanComment) : undefined;
  return comment ? changeLine(comment, pr.votes).rowHeadline : null;
}

/** The waiting phrase's own status: its code's tone when the attention comes from elsewhere. */
export function waitingStatus(pr: PullRequest): ItemStatus {
  if (attentionReason(pr) === null) return prStatus(pr);
  return toneStatus(codeTone(pr.waiting_code), pr);
}

export function ackPhrase(pr: PullRequest, now: Date): string | null {
  if (!pr.ack) return null;
  const until = parseMoment(pr.ack.until);
  return until ? devCopy.ackPhrase.until(shortDate(until.date, now)) : devCopy.ackPhrase.open;
}

export function approvals(votes: Vote[]): number {
  return votes.filter((vote) => vote.vote === 'approved' || vote.vote === 'approved with suggestions').length;
}

/** The tone of a status in a row's context line; quiet parts stay secondary. */
export function partTone(status: ItemStatus): ContextPart['tone'] {
  switch (status) {
    case 'attention':
      return 'attention';
    case 'waiting':
    case 'running':
      return 'pending';
    case 'ready':
      return 'ok';
    default:
      return undefined;
  }
}

function toned(text: string, status: ItemStatus): ContextPart {
  const tone = partTone(status);
  return tone ? { text, tone } : { text };
}

/** `#412` · CI à réparer · 2 approbations (the repo is the sub-header's). */
export function prContext(pr: PullRequest, now: Date, { indent = false } = {}): ContextPart[] {
  const parts: ContextPart[] = [{ text: `#${pr.number}`, mono: true }];
  const reason = attentionReason(pr);
  const ack = ackPhrase(pr, now);
  if (ack !== null) {
    parts.push({ text: ack });
  } else if (reason !== null) {
    parts.push({ text: reason, tone: 'attention' });
    const status = waitingStatus(pr);
    parts.push(status === 'quiet' ? { text: waitingPhrase(pr) } : toned(waitingPhrase(pr), status));
  } else if (pr.attention || pr.tone === 'ok' || pr.tone === 'pending') {
    parts.push(toned(waitingPhrase(pr), prStatus(pr)));
  } else {
    parts.push({ text: waitingPhrase(pr) });
  }
  if (indent && pr.after !== null) parts.push({ text: devCopy.after(pr.after) });
  const count = approvals(pr.votes);
  if (count > 0) parts.push({ text: devCopy.approvals(count) });
  return parts;
}

// --- Sections of the PR list (DESIGN §6.2) --------------------------------------------------

export type PRSectionId = 'attention' | 'review' | 'others' | 'ready' | 'parked' | 'recent';
export const PR_SECTIONS: PRSectionId[] = ['attention', 'review', 'others', 'ready', 'parked', 'recent'];
export const COLLAPSED_BY_DEFAULT: PRSectionId[] = ['parked', 'recent'];

export function prSection(pr: PullRequest): PRSectionId {
  if (isFinal(pr.status)) return 'recent';
  if (pr.parked) return 'parked';
  if (pr.attention) return 'attention';
  if (pr.reviewed || pr.waiting_code === 'merge') return 'ready';
  return 'others';
}

export type PRListItem =
  | { kind: 'pr'; id: string; repo: string; number: number; pr: PullRequest }
  | { kind: 'review'; id: string; repo: string; number: number; review: ReviewRequest }
  | { kind: 'recent'; id: string; repo: string; number: number; recent: RecentPR };

export interface RepoGroup<T> {
  repo: string;
  items: T[];
}

/** Items grouped by repo, in the server's order (repo, then merge order). */
export function groupByRepo<T>(items: T[], repo: (item: T) => string): RepoGroup<T>[] {
  const groups: RepoGroup<T>[] = [];
  for (const item of items) {
    const key = repo(item);
    const group = groups.find((g) => g.repo === key);
    if (group) group.items.push(item);
    else groups.push({ repo: key, items: [item] });
  }
  return groups;
}

export interface PRFilter {
  host: Host | null;
  repo: string | null;
  unreadOnly: boolean;
}

export const NO_FILTER: PRFilter = { host: null, repo: null, unreadOnly: false };

export function filterActive(filter: PRFilter): boolean {
  return filter.host !== null || filter.repo !== null || filter.unreadOnly;
}

function keeps(filter: PRFilter, host: Host, repo: string, unread: boolean): boolean {
  if (filter.host !== null && filter.host !== host) return false;
  if (filter.repo !== null && filter.repo !== repo) return false;
  return !filter.unreadOnly || unread;
}

export interface PRListSection {
  id: PRSectionId;
  groups: RepoGroup<PRListItem>[];
  count: number;
  mergeable: number;
}

export function prSections(activity: DevActivity, filter: PRFilter = NO_FILTER): PRListSection[] {
  const buckets = new Map<PRSectionId, PRListItem[]>();
  const add = (id: PRSectionId, item: PRListItem) => buckets.set(id, [...(buckets.get(id) ?? []), item]);
  for (const pr of activity.prs) {
    if (keeps(filter, pr.host, pr.repo, pr.unread > 0)) {
      add(prSection(pr), { kind: 'pr', id: pr.id, repo: pr.repo, number: pr.number, pr });
    }
  }
  for (const review of activity.reviews) {
    if (keeps(filter, review.host, review.repo, true)) {
      add('review', { kind: 'review', id: review.id, repo: review.repo, number: review.number, review });
    }
  }
  const shown = new Set(activity.prs.map((pr) => pr.id));
  for (const recent of activity.recent) {
    if (!shown.has(recent.id) && keeps(filter, recent.host, recent.repo, false)) {
      add('recent', { kind: 'recent', id: recent.id, repo: recent.repo, number: recent.number, recent });
    }
  }
  return PR_SECTIONS.flatMap((id) => {
    const items = buckets.get(id);
    if (!items || items.length === 0) return [];
    return [
      {
        id,
        groups: groupByRepo(items, (item) => item.repo),
        count: items.length,
        mergeable: items.filter((item) => item.kind === 'pr' && item.pr.can_merge).length,
      },
    ];
  });
}

export function repos(activity: DevActivity): string[] {
  return [...new Set([...activity.prs.map((pr) => pr.repo), ...activity.reviews.map((r) => r.repo)])];
}

// --- CI ---------------------------------------------------------------------------------------

const failing = (state: CheckState) => state === 'failed' || state === 'broken';

export function checkWord(state: CheckState): string {
  const words = devCopy.check as unknown as Record<string, string>;
  return typeof words[state] === 'string' ? words[state] : devCopy.check.unknown;
}

/** "CI échouée · 1 optionnelle échouée". */
export function ciSummary(pr: PullRequest): string {
  const optionalFailed = pr.checks.filter((c) => !c.required && failing(c.state)).length;
  const requiredFailed = pr.checks.filter((c) => c.required && (failing(c.state) || c.state === 'expired')).length;
  let head: string;
  switch (pr.ci_state) {
    case 'failed':
      head = requiredFailed === 0 && optionalFailed > 0 ? devCopy.ci.greenRequired : devCopy.ci.failed;
      break;
    case 'green':
      head = devCopy.ci.green;
      break;
    case 'running':
      head = devCopy.ci.running;
      break;
    case 'none':
      return devCopy.ci.none;
    default:
      head = pr.ci;
  }
  return optionalFailed > 0 ? `${head} · ${devCopy.ci.optionalFailed(optionalFailed)}` : head;
}

export function rerunnableChecks(pr: PullRequest): Check[] {
  return pr.checks.filter((c) => c.can_rerun && failing(c.state));
}

/**
 * The hub reads this check's job from GitHub: a GitHub PR whose check links exactly to an
 * Actions job of the PR's own repo (docs/hub-api.md §7.1).
 */
export function readsJob(pr: PullRequest, check: Check): boolean {
  if (pr.host !== 'github' || !check.link) return false;
  let job: URL;
  let pull: URL;
  try {
    job = new URL(check.link);
    pull = new URL(pr.url);
  } catch {
    return false;
  }
  if (job.protocol !== 'https:' || job.host !== 'github.com' || job.search || job.hash) return false;
  const parts = job.pathname.split('/').slice(1);
  const repo = pull.pathname.split('/').filter(Boolean).slice(0, 2).map((p) => p.toLowerCase());
  if (parts.length !== 7 || parts[2] !== 'actions' || parts[3] !== 'runs' || parts[5] !== 'job') return false;
  if (![parts[4], parts[6]].every((p) => p !== undefined && /^\d+$/.test(p))) return false;
  return parts[0]?.toLowerCase() === repo[0] && parts[1]?.toLowerCase() === repo[1];
}

// --- Change lines (DESIGN §6.3, §6.4) -------------------------------------------------------

export type ChangeLineKind = 'comment' | 'vote' | 'status' | 'check' | 'conflict' | 'ciGreen' | 'other';

export interface ChangeLine {
  kind: ChangeLineKind;
  headline: string;
  /** The line of an unfolded row or a row's context, where no quote follows. */
  rowHeadline: string;
  author: string | null;
  bot: boolean;
  file: string | null;
  /** Someone else's words: plain quoted text, links never live. */
  quote: string | null;
  /** A machine line in monospaced: `build réussi → échoué`. */
  detail: string | null;
  /** The line tells the item's state (closed, reopened), not a label. */
  tellsState: boolean;
}

export function unlinked(text: string): string {
  return text
    .replace(/https?:\/\/\S+/g, '')
    .replace(/ {2,}/g, ' ')
    .trim();
}

function shownState(word: string): string {
  const words = devCopy.check as unknown as Record<string, string>;
  const known = ['passed', 'failed', 'broken', 'expired', 'skipped', 'queued', 'running'];
  return known.includes(word.toLowerCase()) ? (words[word.toLowerCase()] ?? word) : word;
}

/** "build passed -> failed https://…" reads "build réussi → échoué", the URL dropped. */
export function machineLine(text: string): string {
  const line = unlinked(text).replace(/->/g, '→').trim();
  return line.replace(/(\S+)( → )(\S+)/g, (_match, from: string, arrow: string, to: string) => `${shownState(from)}${arrow}${shownState(to)}`);
}

export function startsWithVowel(name: string): boolean {
  const first = name.charAt(0).toLowerCase();
  return first !== '' && 'aeiouyàâäéèêëîïôöùûü'.includes(first);
}

function checkHeadline(text: string): string {
  const lower = text.toLowerCase();
  if (lower === 'ci failed') return devCopy.ci.failed;
  if (lower === 'ci green' || lower === 'ci passed') return devCopy.ci.green;
  if (lower.includes('-> failed')) return devCopy.change.checkFailed;
  if (lower.includes('-> passed')) return devCopy.change.checkPassed;
  return devCopy.change.check;
}

function statusHeadline(text: string, issue: boolean): string {
  const lower = text.toLowerCase().trim();
  if (lower === 'closed (not planned)') return devCopy.issue.closedNotPlanned;
  if (lower === 'closed (completed)') return devCopy.issue.closedCompleted;
  if (lower === 'reopened') return issue ? devCopy.issue.changeReopened : devCopy.change.reopened;
  if (lower.startsWith('labeled ')) {
    const label = text.trim().slice(8);
    return issue ? devCopy.issue.changeLabeled(label) : devCopy.change.labeled(label);
  }
  if (lower.startsWith('unlabeled ')) {
    const label = text.trim().slice(10);
    return issue ? devCopy.issue.changeUnlabeled(label) : devCopy.change.unlabeled(label);
  }
  const arrow = lower.indexOf('->');
  if (arrow >= 0) {
    const to = lower.slice(arrow + 2).trim();
    if (to === 'merged' || to === 'completed') return devCopy.change.merged;
    if (to === 'closed') return issue ? devCopy.issue.closed : devCopy.change.closed;
    if (to === 'abandoned') return devCopy.change.abandoned;
    if (to === 'open' || to === 'active') return devCopy.change.reopened;
  }
  return machineLine(text);
}

function issueComment(author: string | null): string {
  if (!author) return devCopy.issue.changeComment;
  return startsWithVowel(author) ? devCopy.issue.changeCommentElided(author) : devCopy.issue.changeCommentBy(author);
}

export function changeLine(change: Change, votes: Vote[] = [], issue = false): ChangeLine {
  const lower = change.text.toLowerCase().trim();
  const isLabel = lower.startsWith('labeled ') || lower.startsWith('unlabeled ');
  const base = { author: change.author, bot: change.bot, file: change.file, quote: null, detail: null };
  let line: Omit<ChangeLine, 'rowHeadline' | 'tellsState'>;
  switch (change.kind) {
    case 'comment': {
      const who = change.author ?? devCopy.change.someone;
      line = {
        ...base,
        kind: 'comment',
        headline: issue ? issueComment(change.author) : who,
        quote: change.excerpt === null ? null : unlinked(change.excerpt),
      };
      break;
    }
    case 'vote': {
      const who = change.author ?? devCopy.change.someone;
      const vote = votes.find((v) => v.reviewer === who);
      line = {
        ...base,
        kind: 'vote',
        headline: vote ? `${who} ${devCopy.vote[vote.vote] ?? devCopy.vote.unknown}` : devCopy.change.voted(who),
      };
      break;
    }
    case 'status':
      line = { ...base, kind: 'status', headline: statusHeadline(change.text, issue) };
      break;
    case 'check':
      line = { ...base, kind: 'check', headline: checkHeadline(change.text), detail: machineLine(change.text) };
      break;
    case 'conflict':
      line = { ...base, kind: 'conflict', headline: devCopy.change.conflict, detail: machineLine(change.text) };
      break;
    case 'ci_green':
      line = { ...base, kind: 'ciGreen', headline: devCopy.change.ciGreen };
      break;
    default:
      line = { ...base, kind: 'other', headline: unlinked(change.text) };
  }
  let rowHeadline = line.headline;
  if (line.kind === 'comment' && !issue) {
    const who = change.author ?? devCopy.change.someone;
    rowHeadline = startsWithVowel(who) ? devCopy.change.commentElided(who) : devCopy.change.commentBy(who);
    if (change.bot) rowHeadline += ` ${devCopy.change.bot}`;
  }
  return { ...line, rowHeadline, tellsState: line.kind === 'status' && !isLabel };
}

// --- Runs and issues --------------------------------------------------------------------------

export function runStatus(run: Build): ItemStatus {
  if (run.ack && run.status === 'failed') return 'acknowledged';
  switch (run.status) {
    case 'queued':
      return 'waiting';
    case 'running':
      return 'running';
    case 'succeeded':
    case 'partially succeeded':
      return 'ready';
    case 'failed':
      return run.attention ? 'attention' : 'quiet';
    default:
      return 'quiet';
  }
}

export function runWord(status: string): string {
  return devCopy.run[status] ?? devCopy.check.unknown;
}

export function triggerWord(trigger: string): string {
  return devCopy.trigger[trigger] ?? devCopy.trigger['unknown'] ?? trigger;
}

export const isRunning = (status: string) => status === 'queued' || status === 'running';

/** "4 min 12", from start to end, or to `now` while it runs; null before it starts. */
export function runDuration(run: Build, now: Date): string | null {
  const started = parseInstant(run.started);
  if (!started) return null;
  const ended = parseInstant(run.ended) ?? now;
  return formatDuration((ended.getTime() - started.getTime()) / 1000);
}

export function issueStatus(issue: Issue): ItemStatus {
  if (issue.state === 'closed') return 'quiet';
  return issue.unread > 0 ? 'waiting' : 'quiet';
}

/** "ouverte", "fermée (terminée)", "fermée (non planifiée)". */
export function issueStateWord(issue: Issue): string {
  if (issue.state === 'open') return devCopy.issue.open;
  if (issue.reason === 'completed') return devCopy.issue.closedCompleted;
  if (issue.reason === 'not planned') return devCopy.issue.closedNotPlanned;
  return devCopy.issue.closed;
}

export const capitalized = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

// --- Freshness -------------------------------------------------------------------------------

const NEVER: SourceFreshness = { refreshed_at: null, refreshed_by: null, stale: false, errors: [] };

export function hostFreshness(activity: DevActivity, host: Host): Freshness {
  return { source: host, value: activity.sources[host] ?? NEVER };
}

/** The hosts the items come from, GitHub first. A host this app does not know is left out. */
export function hostsOf(items: { host: Host }[]): Host[] {
  return (['github', 'gitlab', 'ado'] as Host[]).filter((host) => items.some((item) => item.host === host));
}

/** Azure DevOps rows past the stale threshold are drawn "as last seen" (DESIGN §4.4). */
export function adoAsLastSeen(activity: DevActivity, now: Date): boolean {
  return level(hostFreshness(activity, 'ado'), now) === 'stale';
}

// --- Actions a state offers (DESIGN §6.3) ----------------------------------------------------

export type PrimaryAction = 'merge' | 'approve' | 'acknowledge' | 'open';

export function primaryAction(pr: PullRequest): PrimaryAction {
  if (isAdo(pr) || isFinal(pr.status)) return 'open';
  if (pr.can_merge && pr.host_actions) return 'merge';
  if (pr.note === 'review requested' && !pr.reviewed && pr.host_actions) return 'approve';
  if (pr.attention) return 'acknowledge';
  return 'open';
}

/** Approve, merge and rerun: GitHub with a token that can act, on an open PR. Never Azure DevOps. */
export function hostActionsAllowed(pr: PullRequest): boolean {
  return pr.host_actions && !isAdo(pr) && !isFinal(pr.status);
}

export function trackingNote(pr: PullRequest): string | null {
  if (!pr.note) return null;
  return devCopy.note[pr.note] ?? pr.note;
}

/** Only an https link leaves the app (never `javascript:` nor a page of this origin). */
export function safeUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).protocol === 'https:' ? url : null;
  } catch {
    return null;
  }
}

/** "Ouvrir" in a bar, "Ouvrir dans le navigateur" in a menu; an Azure DevOps link names its host. */
export function openLabel(host: Host, place: 'menu' | 'primary' = 'primary'): string {
  if (host === 'ado') return devCopy.action.openAdo;
  return place === 'menu' ? devCopy.action.openBrowser : devCopy.action.open;
}
