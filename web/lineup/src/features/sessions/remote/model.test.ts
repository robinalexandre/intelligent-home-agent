import { beforeEach, describe, expect, it } from 'vitest';
import { HubError } from '../../../api/errors';
import { readCommand, readPrompt, readSessionRights, readStatus, type PromptQuestion } from '../../../api/sessionsRemote';
import { inEnglish } from '../../../test/english';
import { answersOf, commandStateText, plainBranch, remoteErrorText, sendBlocker, shownCommands, toggled } from './model';
import { commands, permissionPrompt, questionPrompt, remoteStatus, rights } from './testFixtures';

beforeEach(() => inEnglish());

describe('reading the hub leniently', () => {
  it('reads the computers and skips what it does not know', () => {
    const status = readStatus({ ...remoteStatus, machines: [...remoteStatus.machines, { enabled: true }, 'nonsense'] });
    expect(status.machines.map((m) => m.machine)).toEqual(['mac', 'windows']);
    expect(status.machines[0]).not.toHaveProperty('later_field');
    expect(status.machines[0]!.repos).toEqual([
      { id: 'widgets', default: true },
      { id: 'gadgets', default: false },
    ]);
    expect(readStatus({}).permission_modes).toEqual(['default', 'acceptEdits', 'plan']);
    expect(readStatus({}).queue_hours).toEqual({ default: 48, max: 168 });
  });

  it('keeps an unknown state readable', () => {
    const command = readCommand({ ...commands[0], state: 'paused_by_a_later_hub', activity: [{ text: 'Reading files' }] });
    expect(command?.state).toBe('unknown');
    expect(commandStateText(command!)).toBe('Unknown state');
    const prompt = readPrompt({ ...permissionPrompt, state: 'pending', decision: 'always' });
    expect(prompt?.decision).toBe('always');
    expect(prompt).not.toHaveProperty('risk');
    expect(readPrompt({ kind: 'permission' })).toBeNull();
  });

  it('reads the rights, and a session no run reported yet', () => {
    const read = readSessionRights(rights, 'x');
    expect(read.rights?.permissions.map((rule) => rule.kind)).toEqual(['allow', 'ask', 'deny']);
    expect(read.rights?.hooks[1]).toEqual({
      event: 'PermissionRequest',
      matcher: null,
      type: 'command',
      command: 'python3 -I session_remote.py hook',
      source: 'runner',
    });
    expect(readSessionRights({ session_id: 'x', machine: null, command_id: null, reported_at: null, rights: null }, 'x').rights).toBeNull();
  });
});

describe('what the screens say', () => {
  it('says where each message stands', () => {
    const read = commands.map((c) => readCommand(c)!);
    expect(read.map(commandStateText)).toEqual([
      'Waiting · the session is open in a terminal',
      'Running on mac',
      'Done',
      'Expired · the computer didn’t pick it up in time',
    ]);
    expect(commandStateText({ ...read[0]!, held: 'busy' })).toBe('Waiting · another message is running');
    expect(commandStateText({ ...read[1]!, stop_requested: true })).toBe('Stopping…');
    expect(commandStateText({ ...read[1]!, state: 'canceled' })).toBe('Canceled');
    expect(shownCommands([read[2]!, read[0]!, read[3]!], 1).map((c) => c.id)).toEqual([read[0]!.id, read[2]!.id]);
  });

  it('says why a computer cannot take a message, but lets an offline one queue', () => {
    const [mac, windows] = readStatus(remoteStatus).machines;
    expect(sendBlocker(mac!)).toBeNull();
    expect(sendBlocker({ ...mac!, online: false })).toBeNull();
    expect(sendBlocker({ ...mac!, computer: 'off' })).toBe('mac turned it off on its side (session_remote.py on).');
    expect(sendBlocker({ ...windows!, enabled: true })).toBe('No runner paired on windows.');
  });

  it('puts the refusals in plain words', () => {
    const refusal = (code: string, status = 403) => new HubError({ code: 'forbidden', status, detail: code, body: { code } });
    expect(remoteErrorText(refusal('untrusted_pairing'))).toMatch(/^This device was paired with a browser’s code/);
    expect(remoteErrorText(refusal('no_passkey'))).toMatch(/^This browser has no passkey/);
    expect(remoteErrorText(refusal('computer_off', 409))).toBe('The computer turned it off on its side: run session_remote.py on there.');
    expect(remoteErrorText(refusal('no_repo', 409))).toMatch(/allows no folder/);
    expect(remoteErrorText(new HubError({ code: 'invalid', status: 422, detail: 'x', field: 'branch' }))).toBe('A plain branch name, with no space.');
  });

  it('builds one answer per question, and refuses an incomplete one', () => {
    const questions = readPrompt(questionPrompt)!.questions as PromptQuestion[];
    const [format, columns] = questions;
    let picks = { [format!.question]: toggled(format!, undefined, 'CSV') };
    expect(answersOf(questions, picks)).toBeNull();
    picks = { ...picks, [columns!.question]: toggled(columns!, toggled(columns!, undefined, 'Date'), 'Payee') };
    expect(answersOf(questions, picks)).toEqual({ 'Which format?': 'CSV', 'Which columns?': ['Date', 'Payee'] });
    picks = { ...picks, [format!.question]: toggled(format!, picks[format!.question], 'JSON') };
    expect(answersOf(questions, picks)?.['Which format?']).toBe('JSON');
    picks = { ...picks, [columns!.question]: { picked: [], own: 'All of them' } };
    expect(answersOf(questions, picks)?.['Which columns?']).toBe('All of them');
  });

  it('checks a branch name as the hub does', () => {
    expect(plainBranch('')).toBe(true);
    expect(plainBranch('feat/export/csv')).toBe(true);
    expect(plainBranch('feat export')).toBe(false);
    expect(plainBranch('-x')).toBe(false);
    expect(plainBranch('a..b')).toBe(false);
  });
});
