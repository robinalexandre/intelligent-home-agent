/**
 * Talking to a session from the web app (docs/hub-api.md §8.4): the computers' switches, the
 * composer and its messages, the prompts and questions, a new session, the rights page, the
 * badge, and nothing of it on a hub without `sessions_remote`.
 */

import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { forgetStepUp } from '../../../auth/passkey';
import { aboutStore } from '../../../shared/assistant';
import { dataStrings, frenchLeft, inEnglish } from '../../../test/english';
import { fixtures } from '../../../test/fixtures';
import { mockFetch, renderApp, signIn, type FetchCall, type MockRoutes } from '../../../test/renderApp';
import { b64url, fakeWebAuthn } from '../../../test/webauthn';
import { SESSION_ID, sessionFixtures } from '../testFixtures';
import { commands, NEW_SESSION_ID, permissionPrompt, questionPrompt, remoteStatus, rights } from './testFixtures';

const NOW = new Date('2026-11-26T14:35:00Z');
const data = dataStrings(sessionFixtures, fixtures.overview, remoteStatus, commands, permissionPrompt, questionPrompt, rights);

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
  inEnglish();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  forgetStepUp();
});

const created = (extra: Record<string, unknown>) => ({
  status: 201,
  body: { command: { ...commands[0], held: null, state: 'queued', ...extra } },
});

function open(path: string, extra: MockRoutes = {}) {
  signIn();
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/sessions': { body: sessionFixtures.sessions },
    'GET /hub/v1/sessions/facets': { body: sessionFixtures.facets },
    [`GET /hub/v1/sessions/${SESSION_ID}`]: { body: sessionFixtures.session },
    [`GET /hub/v1/sessions/${SESSION_ID}/messages`]: { body: sessionFixtures.messages },
    'GET /hub/v1/sessions/remote': { body: remoteStatus },
    'GET /hub/v1/sessions/remote/commands': { body: { commands } },
    'GET /hub/v1/sessions/remote/prompts': { body: { prompts: [permissionPrompt, questionPrompt] } },
    [`GET /hub/v1/sessions/${SESSION_ID}/rights`]: { body: rights },
    ...extra,
  });
  return { ...renderApp(path), calls };
}

const posted = (calls: FetchCall[], path: string) => calls.filter((call) => call.method !== 'GET' && call.path === path);
const main = () => document.querySelector('main')!;

describe('without the feature', () => {
  it('shows nothing of it on a hub that does not list sessions_remote', async () => {
    aboutStore.set({ ...aboutStore.get(), features: ['sessions'] });
    const { calls } = open(`/session/${SESSION_ID}`);
    expect(await screen.findByRole('heading', { level: 1, name: 'Fix the statement importer dates' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New session' })).toBeNull();
    expect(screen.queryByRole('textbox', { name: 'Message to the session' })).toBeNull();
    expect(calls.some((call) => call.path.startsWith('/hub/v1/sessions/remote'))).toBe(false);
  });

  it('hides it too when the hub answers 404', async () => {
    open(`/session/${SESSION_ID}`, { 'GET /hub/v1/sessions/remote': { status: 404, body: { code: 'not_found', detail: 'Not found.' } } });
    expect(await screen.findByRole('heading', { level: 1, name: 'Fix the statement importer dates' })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole('button', { name: 'New session' })).toBeNull());
    expect(screen.queryByRole('textbox', { name: 'Message to the session' })).toBeNull();
  });
});

describe('the computers’ switches', () => {
  it('lists each computer with its runner and its own switch', async () => {
    open('/settings/sessions');
    const section = await screen.findByRole('region', { name: 'Pilot sessions from Lineup' });
    expect(within(section).getByRole('switch', { name: 'mac' })).toBeChecked();
    expect(within(section).getByRole('switch', { name: 'windows' })).not.toBeChecked();
    expect(section).toHaveTextContent('Ready');
    expect(section).toHaveTextContent('Online · asked 1 min ago');
    expect(section).toHaveTextContent('Allowed folders: widgets, gadgets');
    expect(section).toHaveTextContent('No runner paired');
    expect(section).toHaveTextContent('The computer hasn’t said yet: run session_remote.py on there');
    expect(screen.getByText(/the computer’s own \(session_remote\.py on on the computer\)/)).toBeInTheDocument();
    expect(frenchLeft(main(), data)).toEqual([]);
  });

  it('says in words why a browser’s pairing cannot turn a computer on', async () => {
    const user = userEvent.setup();
    const { calls } = open('/settings/sessions', {
      'PUT /hub/v1/sessions/remote/machines/windows': {
        status: 403,
        body: { code: 'untrusted_pairing', detail: 'This app was paired with a browser code.' },
      },
    });
    await user.click(await screen.findByRole('switch', { name: 'windows' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/^This device was paired with a browser’s code/);
    expect(posted(calls, '/hub/v1/sessions/remote/machines/windows')[0]?.body).toEqual({ enabled: true });
    await waitFor(() => expect(screen.getByRole('switch', { name: 'windows' })).not.toBeChecked());
  });

  it('turns a computer off', async () => {
    const user = userEvent.setup();
    const { calls } = open('/settings/sessions', {
      'PUT /hub/v1/sessions/remote/machines/mac': { body: { machine: { ...remoteStatus.machines[0], enabled: false, ready: false } } },
    });
    await user.click(await screen.findByRole('switch', { name: 'mac' }));
    expect(await screen.findByText('mac is no longer piloted from Lineup.')).toBeInTheDocument();
    expect(posted(calls, '/hub/v1/sessions/remote/machines/mac')[0]?.body).toEqual({ enabled: false });
  });

  it('is reached from Settings', async () => {
    open('/settings');
    expect(await screen.findByText('Pilot Claude Code sessions from Lineup, one computer at a time.')).toBeInTheDocument();
    expect(screen.getByText('Pilot Claude Code sessions from Lineup, one computer at a time.').closest('a')).toHaveAttribute('href', '/lineup/settings/sessions');
  });
});

describe('a session from Lineup', () => {
  it('shows the messages sent, the prompts, and sends one more', async () => {
    const user = userEvent.setup();
    const { calls } = open(`/session/${SESSION_ID}`, {
      'POST /hub/v1/sessions/remote/send': created({ id: 'rc_0000000000000009', text: 'Now the docs' }),
    });
    const list = await screen.findByRole('list', { name: 'Messages from Lineup' });
    expect(list).toHaveTextContent('Waiting · the session is open in a terminal');
    expect(list).toHaveTextContent('Running on mac');
    expect(list).toHaveTextContent('Done');
    expect(list).toHaveTextContent('Expired · the computer didn’t pick it up in time');
    expect(screen.getByRole('listitem', { name: 'Claude asks to use Bash' })).toHaveTextContent('npm test');

    const box = screen.getByRole('textbox', { name: 'Message to the session' });
    await user.type(box, 'Now the docs');
    await user.selectOptions(screen.getByRole('combobox', { name: 'Mode' }), 'plan');
    await user.click(screen.getByRole('button', { name: 'Send' }));
    expect(await screen.findByText('Sent. mac runs it as soon as it can.')).toBeInTheDocument();
    const [send] = posted(calls, '/hub/v1/sessions/remote/send');
    expect(send?.body).toEqual({ session_id: SESSION_ID, text: 'Now the docs', permission_mode: 'plan' });
    expect(send?.headers.get('Idempotency-Key')).toBeTruthy();
    expect(box).toHaveValue('');
    expect(screen.getByRole('link', { name: 'Rights granted' })).toHaveAttribute('href', `/lineup/session/${SESSION_ID}/rights`);
    expect(frenchLeft(main(), data)).toEqual([]);
  });

  it('cancels a message that waits', async () => {
    const user = userEvent.setup();
    const { calls } = open(`/session/${SESSION_ID}`, {
      'POST /hub/v1/sessions/remote/commands/rc_0000000000000001/cancel': { body: { command: { ...commands[0], state: 'canceled' } } },
    });
    const list = await screen.findByRole('list', { name: 'Messages from Lineup' });
    const [first] = within(list).getAllByRole('button', { name: 'Cancel' });
    await user.click(first!);
    expect(await screen.findByText('Message canceled.')).toBeInTheDocument();
    expect(posted(calls, '/hub/v1/sessions/remote/commands/rc_0000000000000001/cancel')).toHaveLength(1);
  });

  it('says why a computer turned off on its side cannot take one', async () => {
    open(`/session/${SESSION_ID}`, {
      'GET /hub/v1/sessions/remote': { body: { ...remoteStatus, machines: [{ ...remoteStatus.machines[0], computer: 'off', ready: false }] } },
    });
    expect(await screen.findByText(/mac turned it off on its side \(session_remote\.py on\)\./)).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Message to the session' })).toBeDisabled();
  });

  it('allows a permission and answers a question', async () => {
    const user = userEvent.setup();
    const { calls } = open(`/session/${SESSION_ID}`, {
      [`POST /hub/v1/sessions/remote/prompts/${permissionPrompt.id}/answer`]: { body: { prompt: { ...permissionPrompt, state: 'answered', decision: 'allow' } } },
      [`POST /hub/v1/sessions/remote/prompts/${questionPrompt.id}/answer`]: { body: { prompt: { ...questionPrompt, state: 'answered' } } },
    });
    const permission = await screen.findByRole('listitem', { name: 'Claude asks to use Bash' });
    await user.click(within(permission).getByRole('button', { name: 'Allow' }));
    expect(await screen.findByText('Allowed.')).toBeInTheDocument();
    expect(posted(calls, `/hub/v1/sessions/remote/prompts/${permissionPrompt.id}/answer`)[0]?.body).toEqual({ decision: 'allow' });

    const question = screen.getByRole('listitem', { name: 'Claude asks a question' });
    const answer = within(question).getByRole('button', { name: 'Answer' });
    expect(answer).toBeDisabled();
    await user.click(within(question).getByRole('radio', { name: /^CSV/ }));
    await user.click(within(question).getByRole('checkbox', { name: 'Date' }));
    await user.click(within(question).getByRole('checkbox', { name: 'Payee' }));
    expect(within(question).getByRole('radio', { name: /^CSV/ })).toBeChecked();
    await user.click(answer);
    expect(await screen.findByText('Answer sent.')).toBeInTheDocument();
    expect(posted(calls, `/hub/v1/sessions/remote/prompts/${questionPrompt.id}/answer`)[0]?.body).toEqual({
      decision: 'allow',
      answers: { 'Which format?': 'CSV', 'Which columns?': ['Date', 'Payee'] },
    });
    expect(frenchLeft(main(), data)).toEqual([]);
  });

  it('denies with a reason', async () => {
    const user = userEvent.setup();
    const { calls } = open(`/session/${SESSION_ID}`, {
      [`POST /hub/v1/sessions/remote/prompts/${permissionPrompt.id}/answer`]: { body: { prompt: { ...permissionPrompt, state: 'answered', decision: 'deny' } } },
    });
    const permission = await screen.findByRole('listitem', { name: 'Claude asks to use Bash' });
    await user.type(within(permission).getByRole('textbox', { name: 'Reason (optional, told to Claude)' }), 'Not on main');
    await user.click(within(permission).getByRole('button', { name: 'Deny' }));
    expect(await screen.findByText('Denied.')).toBeInTheDocument();
    expect(posted(calls, `/hub/v1/sessions/remote/prompts/${permissionPrompt.id}/answer`)[0]?.body).toEqual({
      decision: 'deny',
      message: 'Not on main',
    });
  });

  it('checks the passkey when the browser needs it, then sends', async () => {
    const webauthn = fakeWebAuthn();
    const user = userEvent.setup();
    let tries = 0;
    const { calls } = open(`/session/${SESSION_ID}`, {
      'POST /hub/v1/sessions/remote/send': () =>
        ++tries === 1 ? { status: 403, body: { code: 'passkey_required', detail: 'Check the passkey.' } } : created({}),
      'POST /hub/v1/passkeys/assertion-options': {
        body: { options: { challenge: b64url('challenge-1'), rpId: 'lineup.example.com', allowCredentials: [], userVerification: 'required' } },
      },
      'POST /hub/v1/passkeys/step-up': { body: { step_up: 'su_token', expires_at: '2026-11-26T14:40:00Z' } },
    });
    await user.type(await screen.findByRole('textbox', { name: 'Message to the session' }), 'Go on');
    await user.click(screen.getByRole('button', { name: 'Send' }));
    expect(await screen.findByText('Sent. mac runs it as soon as it can.')).toBeInTheDocument();
    const sends = posted(calls, '/hub/v1/sessions/remote/send');
    expect(sends).toHaveLength(2);
    expect(sends[1]!.headers.get('Idempotency-Key')).toBe(sends[0]!.headers.get('Idempotency-Key'));
    expect(webauthn.get).toHaveBeenCalledTimes(1);
    webauthn.restore();
  });

  it('starts a new session and opens it', async () => {
    const user = userEvent.setup();
    const { calls, router } = open('/session', {
      'POST /hub/v1/sessions/remote/start': created({ id: 'rc_000000000000000a', kind: 'start', session_id: NEW_SESSION_ID }),
    });
    await user.click(await screen.findByRole('button', { name: 'New session' }));
    const dialog = screen.getByRole('dialog', { name: 'New session' });
    expect(within(dialog).getByRole('combobox', { name: 'Computer' })).toHaveValue('mac');
    expect(within(within(dialog).getByRole('combobox', { name: 'Computer' })).queryByRole('option', { name: 'windows' })).toBeNull();
    expect(within(dialog).getByRole('combobox', { name: 'Repository' })).toHaveValue('widgets');
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'Repository' }), 'gadgets');
    const branch = within(dialog).getByRole('textbox', { name: 'Branch (optional)' });
    await user.type(branch, 'feat x');
    expect(within(dialog).getByText('A plain branch name, with no space.')).toBeInTheDocument();
    await user.clear(branch);
    await user.type(branch, 'feat/export/csv');
    await user.type(within(dialog).getByRole('textbox', { name: 'First message' }), 'Add a CSV export');
    expect(frenchLeft(dialog, data, ['feat/export/csv'])).toEqual([]);
    await user.click(within(dialog).getByRole('button', { name: 'Start' }));
    await waitFor(() => expect(router.state.location.pathname).toBe(`/lineup/session/${NEW_SESSION_ID}`));
    expect(posted(calls, '/hub/v1/sessions/remote/start')[0]?.body).toEqual({
      machine: 'mac',
      repo: 'gadgets',
      branch: 'feat/export/csv',
      text: 'Add a CSV export',
      permission_mode: 'default',
    });
  });

  it('says a computer offers no folder', async () => {
    const user = userEvent.setup();
    open('/session', {
      'POST /hub/v1/sessions/remote/start': { status: 409, body: { code: 'no_repo', detail: 'No folder.' } },
    });
    await user.click(await screen.findByRole('button', { name: 'New session' }));
    const dialog = screen.getByRole('dialog', { name: 'New session' });
    await user.type(within(dialog).getByRole('textbox', { name: 'First message' }), 'Hello');
    await user.click(within(dialog).getByRole('button', { name: 'Start' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('This computer allows no folder (session_remote.py allow <folder>).');
  });
});

describe('the rights granted', () => {
  it('lists the rules, the modes, the hooks and their files', async () => {
    open(`/session/${SESSION_ID}/rights`);
    expect(await screen.findByRole('heading', { level: 1, name: 'Rights granted' })).toBeInTheDocument();
    const rules = await screen.findByRole('region', { name: 'Permission rules' });
    expect(within(rules).getByRole('heading', { name: /Allowed without asking/ })).toBeInTheDocument();
    expect(within(rules).getByRole('heading', { name: /Asks first/ })).toBeInTheDocument();
    expect(within(rules).getByRole('heading', { name: /^Denied/ })).toBeInTheDocument();
    expect(rules).toHaveTextContent('Bash(npm test:*)Project');
    expect(rules).toHaveTextContent('Bash(git push:*)Local');
    const hooks = screen.getByRole('region', { name: 'Hooks' });
    expect(hooks).toHaveTextContent('PostToolUse · Edit');
    expect(hooks).toHaveTextContent('PermissionRequest · every tool');
    expect(hooks).toHaveTextContent('Added by the runner');
    expect(screen.getByRole('region', { name: 'Settings files' })).toHaveTextContent('.claude/settings.local.jsonLocalmissing');
    expect(screen.getByText('This run’s mode').nextSibling).toHaveTextContent('Ask before acting');
    expect(screen.getByText('Default mode').nextSibling).toHaveTextContent('Accept edits');
    expect(screen.getByRole('note')).toHaveTextContent('More than 200 rules or 50 hooks: the rest is left out.');
    expect(screen.getByText('Reported by mac, 4 min ago')).toBeInTheDocument();
    expect(frenchLeft(main(), data)).toEqual([]);
  });

  it('says when no run reported them yet', async () => {
    open(`/session/${SESSION_ID}/rights`, {
      [`GET /hub/v1/sessions/${SESSION_ID}/rights`]: { body: { session_id: SESSION_ID, machine: null, command_id: null, reported_at: null, rights: null } },
    });
    expect(await screen.findByText('No run from Lineup has reported its rights for this session yet.')).toBeInTheDocument();
  });

  it('reads « Droits accordés » in French', async () => {
    aboutStore.set({ ...aboutStore.get(), languages: ['fr'] });
    const { languageChoice } = await import('../../../shared/i18n');
    languageChoice.set(null);
    open(`/session/${SESSION_ID}/rights`);
    expect(await screen.findByRole('heading', { level: 1, name: 'Droits accordés' })).toBeInTheDocument();
    expect((await screen.findAllByText('Ajouté par le runner')).length).toBeGreaterThan(0);
  });
});

describe('the badge on Sessions', () => {
  it('counts the prompts waiting on every computer', async () => {
    open('/today');
    const sidebar = await screen.findByRole('complementary', { name: 'Sidebar' });
    expect(await within(sidebar).findByLabelText('2 requests waiting')).toHaveTextContent('2');
  });
});
