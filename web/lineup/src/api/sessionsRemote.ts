/**
 * Talking to a session from the app (docs/hub-api.md §8.4): each computer's switch, the
 * messages sent and the sessions started (commands), the permission prompts and questions
 * a run asks, and the rights a run reported. Every answer is read leniently: an unknown
 * field is skipped, an unknown value falls back, so a newer hub never breaks the screen.
 */

import type { HubClient } from './client';
import type { Instant } from './types';

export type PermissionMode = 'default' | 'acceptEdits' | 'plan' | (string & {});
export type ComputerSwitch = 'on' | 'off' | null;

export interface RemoteRepo {
  id: string;
  default: boolean;
}

export interface RemoteMachine {
  machine: string;
  enabled: boolean;
  computer: ComputerSwitch;
  runner: boolean;
  online: boolean;
  last_poll_at: Instant | null;
  repos: RemoteRepo[];
  coder: boolean;
  runner_version: string | null;
  ready: boolean;
}

export interface RemoteStatus {
  machines: RemoteMachine[];
  queue_hours: { default: number; max: number };
  prompt_minutes: number;
  permission_modes: PermissionMode[];
}

export type CommandState = 'queued' | 'running' | 'done' | 'failed' | 'canceled' | 'expired' | 'unknown';
export type CommandHeld = 'open_in_terminal' | 'busy' | (string & {}) | null;

export interface PromptOption {
  label: string;
  description: string | null;
}

export interface PromptQuestion {
  question: string;
  header: string | null;
  multi_select: boolean;
  options: PromptOption[];
}

export type PromptKind = 'permission' | 'question' | 'plan' | (string & {});
export type PromptState = 'pending' | 'answered' | 'expired' | 'canceled' | 'unknown';

export interface RemotePrompt {
  id: string;
  command_id: string | null;
  session_id: string | null;
  machine: string | null;
  kind: PromptKind;
  tool: string | null;
  summary: string | null;
  detail: string | null;
  questions: PromptQuestion[] | null;
  state: PromptState;
  decision: string | null;
  message: string | null;
  answers: Record<string, unknown> | null;
  created_at: Instant | null;
  expires_at: Instant | null;
  answered_at: Instant | null;
}

export interface RemoteCommand {
  id: string;
  machine: string;
  kind: 'send' | 'start' | (string & {});
  session_id: string;
  repo: string | null;
  branch: string | null;
  permission_mode: PermissionMode;
  text: string | null;
  state: CommandState;
  held: CommandHeld;
  stop_requested: boolean;
  created_at: Instant | null;
  expires_at: Instant | null;
  started_at: Instant | null;
  finished_at: Instant | null;
  detail: string | null;
  prompt: RemotePrompt | null;
}

export type RuleKind = 'allow' | 'ask' | 'deny';

export interface RightsRule {
  kind: RuleKind;
  rule: string;
  source: string;
}

export interface RightsHook {
  event: string;
  matcher: string | null;
  type: string | null;
  command: string;
  source: string;
}

export interface RightsFile {
  source: string;
  path: string;
  found: boolean;
}

export interface Rights {
  permission_mode: PermissionMode | null;
  default_mode: { value: string; source: string } | null;
  permissions: RightsRule[];
  hooks: RightsHook[];
  files: RightsFile[];
  truncated: boolean;
}

export interface SessionRights {
  session_id: string;
  machine: string | null;
  command_id: string | null;
  reported_at: Instant | null;
  rights: Rights | null;
}

export interface Answer {
  decision: 'allow' | 'deny';
  message?: string;
  answers?: Record<string, string | string[]>;
}

// --- Lenient readers ---------------------------------------------------------------------

type Raw = Record<string, unknown>;

const obj = (value: unknown): Raw => (value && typeof value === 'object' && !Array.isArray(value) ? (value as Raw) : {});
const str = (value: unknown): string | null => (typeof value === 'string' ? value : null);
const bool = (value: unknown): boolean => value === true;
const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const num = (value: unknown, fallback: number): number =>
  typeof value === 'number' && Number.isFinite(value) ? value : fallback;

function oneOf<T extends string>(value: unknown, known: readonly T[], fallback: T): T {
  return typeof value === 'string' && (known as readonly string[]).includes(value) ? (value as T) : fallback;
}

export function readMachine(raw: unknown): RemoteMachine | null {
  const m = obj(raw);
  const machine = str(m.machine);
  if (!machine) return null;
  return {
    machine,
    enabled: bool(m.enabled),
    computer: m.computer === 'on' || m.computer === 'off' ? m.computer : null,
    runner: bool(m.runner),
    online: bool(m.online),
    last_poll_at: str(m.last_poll_at),
    repos: list(m.repos)
      .map((repo) => {
        const r = obj(repo);
        const id = str(r.id);
        return id ? { id, default: bool(r.default) } : null;
      })
      .filter((repo): repo is RemoteRepo => repo !== null),
    coder: bool(m.coder),
    runner_version: str(m.runner_version),
    ready: bool(m.ready),
  };
}

export function readStatus(raw: unknown): RemoteStatus {
  const s = obj(raw);
  const hours = obj(s.queue_hours);
  const modes = list(s.permission_modes).filter((mode): mode is string => typeof mode === 'string');
  return {
    machines: list(s.machines)
      .map(readMachine)
      .filter((machine): machine is RemoteMachine => machine !== null),
    queue_hours: { default: num(hours.default, 48), max: num(hours.max, 168) },
    prompt_minutes: num(s.prompt_minutes, 30),
    permission_modes: modes.length > 0 ? modes : ['default', 'acceptEdits', 'plan'],
  };
}

function readQuestion(raw: unknown): PromptQuestion | null {
  const q = obj(raw);
  const question = str(q.question);
  if (!question) return null;
  return {
    question,
    header: str(q.header),
    multi_select: bool(q.multi_select),
    options: list(q.options)
      .map((option) => {
        const o = obj(option);
        const label = str(o.label);
        return label ? { label, description: str(o.description) } : null;
      })
      .filter((option): option is PromptOption => option !== null),
  };
}

export function readPrompt(raw: unknown): RemotePrompt | null {
  const p = obj(raw);
  const id = str(p.id);
  if (!id) return null;
  const questions = Array.isArray(p.questions)
    ? p.questions.map(readQuestion).filter((question): question is PromptQuestion => question !== null)
    : null;
  return {
    id,
    command_id: str(p.command_id),
    session_id: str(p.session_id),
    machine: str(p.machine),
    kind: str(p.kind) ?? 'permission',
    tool: str(p.tool),
    summary: str(p.summary),
    detail: str(p.detail),
    questions,
    state: oneOf<PromptState>(p.state, ['pending', 'answered', 'expired', 'canceled'], 'unknown'),
    decision: str(p.decision),
    message: str(p.message),
    answers: p.answers && typeof p.answers === 'object' ? (p.answers as Record<string, unknown>) : null,
    created_at: str(p.created_at),
    expires_at: str(p.expires_at),
    answered_at: str(p.answered_at),
  };
}

const COMMAND_STATES = ['queued', 'running', 'done', 'failed', 'canceled', 'expired'] as const;

export function readCommand(raw: unknown): RemoteCommand | null {
  const c = obj(raw);
  const id = str(c.id);
  if (!id) return null;
  return {
    id,
    machine: str(c.machine) ?? '',
    kind: str(c.kind) ?? 'send',
    session_id: str(c.session_id) ?? '',
    repo: str(c.repo),
    branch: str(c.branch),
    permission_mode: str(c.permission_mode) ?? 'default',
    text: str(c.text),
    state: oneOf<CommandState>(c.state, COMMAND_STATES, 'unknown'),
    held: str(c.held),
    stop_requested: bool(c.stop_requested),
    created_at: str(c.created_at),
    expires_at: str(c.expires_at),
    started_at: str(c.started_at),
    finished_at: str(c.finished_at),
    detail: str(c.detail),
    prompt: c.prompt ? readPrompt(c.prompt) : null,
  };
}

function readRights(raw: unknown): Rights | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = obj(raw);
  const mode = obj(r.default_mode);
  const modeValue = str(mode.value);
  return {
    permission_mode: str(r.permission_mode),
    default_mode: modeValue ? { value: modeValue, source: str(mode.source) ?? '' } : null,
    permissions: list(r.permissions)
      .map((item) => {
        const p = obj(item);
        const rule = str(p.rule);
        const kind = str(p.kind);
        if (!rule || (kind !== 'allow' && kind !== 'ask' && kind !== 'deny')) return null;
        return { kind, rule, source: str(p.source) ?? '' } as RightsRule;
      })
      .filter((rule): rule is RightsRule => rule !== null),
    hooks: list(r.hooks)
      .map((item) => {
        const h = obj(item);
        const event = str(h.event);
        if (!event) return null;
        return {
          event,
          matcher: str(h.matcher),
          type: str(h.type),
          command: str(h.command) ?? '',
          source: str(h.source) ?? '',
        } as RightsHook;
      })
      .filter((hook): hook is RightsHook => hook !== null),
    files: list(r.files)
      .map((item) => {
        const f = obj(item);
        const path = str(f.path);
        return path ? { source: str(f.source) ?? '', path, found: bool(f.found) } : null;
      })
      .filter((file): file is RightsFile => file !== null),
    truncated: bool(r.truncated),
  };
}

export function readSessionRights(raw: unknown, sessionId: string): SessionRights {
  const s = obj(raw);
  return {
    session_id: str(s.session_id) ?? sessionId,
    machine: str(s.machine),
    command_id: str(s.command_id),
    reported_at: str(s.reported_at),
    rights: readRights(s.rights),
  };
}

const commandOf = (raw: unknown): RemoteCommand => {
  const command = readCommand(obj(raw).command);
  if (!command) throw new Error('The hub answered without a command.');
  return command;
};

// --- Calls -------------------------------------------------------------------------------

const enc = encodeURIComponent;

export async function getRemote(client: HubClient, signal?: AbortSignal): Promise<RemoteStatus> {
  return readStatus(await client.request<unknown>('/sessions/remote', { signal }));
}

export async function setMachineEnabled(client: HubClient, machine: string, enabled: boolean): Promise<RemoteMachine | null> {
  const answer = await client.request<unknown>(`/sessions/remote/machines/${enc(machine)}`, {
    method: 'PUT',
    body: { enabled },
  });
  return readMachine(obj(answer).machine);
}

export async function sendToSession(
  client: HubClient,
  body: { session_id: string; text: string; permission_mode?: PermissionMode },
  idempotencyKey: string,
): Promise<RemoteCommand> {
  return commandOf(await client.request<unknown>('/sessions/remote/send', { method: 'POST', body, idempotencyKey }));
}

export async function startSession(
  client: HubClient,
  body: { machine: string; repo?: string; branch?: string; text: string; permission_mode?: PermissionMode },
  idempotencyKey: string,
): Promise<RemoteCommand> {
  return commandOf(await client.request<unknown>('/sessions/remote/start', { method: 'POST', body, idempotencyKey }));
}

export async function listCommands(
  client: HubClient,
  query: { session_id?: string; machine?: string; active?: boolean; limit?: number },
  signal?: AbortSignal,
): Promise<RemoteCommand[]> {
  const answer = await client.request<unknown>('/sessions/remote/commands', {
    query: { session_id: query.session_id, machine: query.machine, active: query.active, limit: query.limit },
    signal,
  });
  return list(obj(answer).commands)
    .map(readCommand)
    .filter((command): command is RemoteCommand => command !== null);
}

export async function cancelCommand(client: HubClient, id: string): Promise<RemoteCommand> {
  return commandOf(await client.request<unknown>(`/sessions/remote/commands/${enc(id)}/cancel`, { method: 'POST' }));
}

export async function listPrompts(
  client: HubClient,
  query: { state?: 'pending'; session_id?: string },
  signal?: AbortSignal,
): Promise<RemotePrompt[]> {
  const answer = await client.request<unknown>('/sessions/remote/prompts', {
    query: { state: query.state, session_id: query.session_id },
    signal,
  });
  return list(obj(answer).prompts)
    .map(readPrompt)
    .filter((prompt): prompt is RemotePrompt => prompt !== null);
}

export async function answerPrompt(client: HubClient, id: string, answer: Answer): Promise<RemotePrompt | null> {
  const body = await client.request<unknown>(`/sessions/remote/prompts/${enc(id)}/answer`, { method: 'POST', body: answer });
  return readPrompt(obj(body).prompt);
}

export async function getRights(client: HubClient, sessionId: string, signal?: AbortSignal): Promise<SessionRights> {
  return readSessionRights(await client.request<unknown>(`/sessions/${enc(sessionId)}/rights`, { signal }), sessionId);
}
