/** What the remote screens say about a computer, a command or a prompt: pure functions, tested alone. */

import { isHubError } from '../../../api/errors';
import type { PromptQuestion, RemoteCommand, RemoteMachine, RemotePrompt } from '../../../api/sessionsRemote';
import { PasskeyCancelled } from '../../../auth/passkey';
import { commonCopy, errorMessage } from '../../../shared/copy';
import { agoAge, parseInstant } from '../../../shared/format';
import { remoteCopy } from './copy';

/** The hub's own code (`remote_off`, `no_passkey`…), which the shared error type may not know. */
export function serverCode(error: unknown): string | null {
  if (!isHubError(error)) return null;
  const raw = error.body?.code;
  return typeof raw === 'string' ? raw : error.code;
}

/** A refusal of §8.4 in plain words. */
export function remoteErrorText(error: unknown): string {
  if (error instanceof PasskeyCancelled) return remoteCopy.error.passkeyCancelled;
  if (!isHubError(error)) return commonCopy.error.unknown;
  const copy = remoteCopy.error;
  switch (serverCode(error)) {
    case 'untrusted_pairing':
      return copy.untrustedPairing;
    case 'no_passkey':
      return copy.noPasskey;
    case 'passkey_required':
      return copy.passkeyRequired;
    case 'remote_off':
      return copy.remoteOff;
    case 'no_runner':
      return copy.noRunner;
    case 'computer_off':
      return copy.computerOff;
    case 'no_repo':
      return copy.noRepo;
    case 'finished':
      return copy.finished;
    case 'answered':
      return copy.answered;
    case 'expired':
      return copy.expired;
    case 'canceled':
      return copy.canceled;
  }
  if (error.code === 'invalid') {
    if (error.field === 'repo') return copy.repo;
    if (error.field === 'branch') return copy.branch;
    if (error.field === 'answers') return copy.answers;
  }
  return errorMessage(error);
}

/** Whether a command still waits or runs. */
export function isActive(command: RemoteCommand): boolean {
  return command.state === 'queued' || command.state === 'running';
}

export function commandStateText(command: RemoteCommand): string {
  const copy = remoteCopy.command;
  switch (command.state) {
    case 'queued':
      if (command.held === 'open_in_terminal') return copy.heldTerminal;
      if (command.held === 'busy') return copy.heldBusy;
      return copy.queued(command.machine);
    case 'running':
      return command.stop_requested ? copy.stopping : copy.running(command.machine);
    case 'done':
      return copy.done;
    case 'failed':
      return copy.failed;
    case 'canceled':
      return copy.canceled;
    case 'expired':
      return copy.expired;
    default:
      return copy.unknown;
  }
}

export type CommandTone = 'pending' | 'running' | 'ok' | 'failed' | 'quiet';

export function commandTone(command: RemoteCommand): CommandTone {
  switch (command.state) {
    case 'queued':
      return 'pending';
    case 'running':
      return 'running';
    case 'done':
      return 'ok';
    case 'failed':
      return 'failed';
    default:
      return 'quiet';
  }
}

/** The label of a permission mode; an unknown one (a newer hub's) as the hub names it. */
export function modeLabel(mode: string): string {
  return remoteCopy.mode[mode] ?? mode;
}

/** Why a message cannot go to this computer now, or null when it can (offline still queues). */
export function sendBlocker(machine: RemoteMachine): string | null {
  const copy = remoteCopy.composer;
  if (!machine.enabled) return copy.off(machine.machine);
  if (!machine.runner) return copy.noRunner(machine.machine);
  if (machine.computer !== 'on') return copy.computerOff(machine.machine);
  return null;
}

/** One line on where a computer's runner stands. */
export function pollLine(machine: RemoteMachine, now: Date): string {
  const copy = remoteCopy.settings;
  const polled = parseInstant(machine.last_poll_at);
  if (!polled) return copy.neverPolled;
  return machine.online ? copy.online(agoAge(polled, now)) : copy.offline(agoAge(polled, now));
}

export function computerLine(machine: RemoteMachine): string {
  const copy = remoteCopy.settings;
  if (machine.computer === 'on') return copy.computerOn;
  if (machine.computer === 'off') return copy.computerOff;
  return copy.computerUnknown;
}

/** The computer's name as people read it: the coder has a name of its own. */
export function machineName(machine: RemoteMachine): string {
  return machine.coder ? `${machine.machine} (${remoteCopy.settings.coder})` : machine.machine;
}

/** The repository picked first: the computer's default, else its first. */
export function defaultRepo(machine: RemoteMachine | undefined): string {
  return machine?.repos.find((repo) => repo.default)?.id ?? machine?.repos[0]?.id ?? '';
}

/** A branch the hub takes (`hub_sessions_remote.valid_branch`); empty is no branch. */
export function plainBranch(text: string): boolean {
  const branch = text.trim();
  if (branch === '') return true;
  if (!/^[A-Za-z0-9_][A-Za-z0-9._/-]{0,199}$/.test(branch) || branch.includes('..') || branch.includes('//') || branch.endsWith('/')) {
    return false;
  }
  return branch.split('/').every((part) => part !== '' && !part.startsWith('.') && !part.endsWith('.lock'));
}

export function promptTitle(prompt: RemotePrompt): string {
  const copy = remoteCopy.prompt;
  if (prompt.kind === 'question') return copy.question;
  if (prompt.kind === 'plan') return copy.plan;
  return prompt.tool ? copy.permission(prompt.tool) : copy.permissionAny;
}

/** What a question card holds: the options ticked and the user's own words. */
export interface QuestionPick {
  picked: string[];
  own: string;
}

/** The `answers` of an allow: one per question, keyed by its text; null while one is missing. */
export function answersOf(
  questions: readonly PromptQuestion[],
  picks: Readonly<Record<string, QuestionPick>>,
): Record<string, string | string[]> | null {
  const answers: Record<string, string | string[]> = {};
  for (const question of questions) {
    const pick = picks[question.question];
    const own = pick?.own.trim() ?? '';
    const picked = pick?.picked ?? [];
    if (own) answers[question.question] = own;
    else if (question.multi_select && picked.length > 0) answers[question.question] = [...picked];
    else if (!question.multi_select && picked.length === 1) answers[question.question] = picked[0]!;
    else return null;
  }
  return answers;
}

/** A tick on an option: a single choice replaces, a multiple one toggles. */
export function toggled(question: PromptQuestion, pick: QuestionPick | undefined, label: string): QuestionPick {
  const current = pick ?? { picked: [], own: '' };
  if (!question.multi_select) return { picked: [label], own: '' };
  const picked = current.picked.includes(label) ? current.picked.filter((l) => l !== label) : [...current.picked, label];
  return { ...current, picked };
}

/** Minutes left before a prompt expires, at least 0; null without a date. */
export function minutesLeft(prompt: RemotePrompt, now: Date): number | null {
  const at = parseInstant(prompt.expires_at);
  if (!at) return null;
  return Math.max(0, Math.ceil((at.getTime() - now.getTime()) / 60_000));
}

/** The latest active commands first, then the few last finished ones. */
export function shownCommands(commands: readonly RemoteCommand[], finished = 3): RemoteCommand[] {
  const active = commands.filter(isActive);
  const done = commands.filter((command) => !isActive(command)).slice(0, finished);
  return [...active, ...done];
}
