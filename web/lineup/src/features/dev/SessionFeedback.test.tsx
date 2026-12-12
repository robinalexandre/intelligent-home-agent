import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SessionDraft } from '../../api/sessionFeedback';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type FetchCall, type MockRoutes } from '../../test/renderApp';
import { aboutStore } from '../../shared/assistant';
import { devFixtures } from './testFixtures';
import { devWriteTiming } from './useDev';

const PR = 'widgets-412-117f2240';
const CONFLICTED = 'widgets-421-385927a7';
const RUN = 'b_29e80fbb';
const API = '/hub/v1';
const SESSION = '3f2a6c1e-0b7d-4c2a-9e51-2a7f0c9d1b42';

const session = {
  id: SESSION,
  space: 'perso',
  kind: 'interactive',
  machine: 'mac',
  repo: 'widgets',
  worktree: null,
  branch: 'fix/importer/paris-dates',
  title: 'Fix the importer',
  last_prompt: null,
  entrypoint: 'cli',
  version: '2.1.0',
  started_at: '2026-12-12T08:00:00Z',
  last_at: '2026-12-12T09:00:00Z',
  messages: 12,
  prompts: 2,
  prs: [],
  open: false,
  state: null,
  agents: 0,
};

const draft = (over: Partial<SessionDraft> = {}): SessionDraft =>
  ({
    topic: 'ci',
    text: 'CI failed on widgets #412.\n\n> build',
    repo: 'widgets',
    branch: 'fix/importer/paris-dates',
    session,
    start: null,
    reason: null,
    can_send: true,
    refusal: null,
    ...over,
  }) as SessionDraft;

const command = (kind: 'send' | 'start') => ({
  command: { id: 'rc_0123456789abcdef', machine: 'mac', kind, session_id: SESSION, state: 'queued', held: null },
});

function open(path: string, routes: MockRoutes = {}) {
  signIn();
  const calls = mockFetch({
    [`GET ${API}/overview`]: { body: fixtures.overview },
    [`GET ${API}/dev`]: { body: devFixtures.dev },
    [`GET ${API}/dev/prs/${PR}/checks/build`]: { body: devFixtures.checkJob },
    [`GET ${API}/dev/builds/${RUN}`]: { body: devFixtures.build },
    ...routes,
  });
  const user = userEvent.setup();
  const view = renderApp(path);
  return { ...view, calls, user };
}

const queued = (calls: FetchCall[]) => calls.filter((c) => c.path.startsWith(`${API}/sessions/remote/s`));
const drafts = (calls: FetchCall[]) => calls.filter((c) => c.path === `${API}/sessions/remote/draft`);

function served(features: string[]) {
  aboutStore.set({ assistant_name: 'Sam', languages: ['fr', 'en'], features });
}

beforeEach(() => {
  devWriteTiming.undoMs = 0;
  vi.stubGlobal('open', vi.fn());
  served(['dev', 'sessions', 'sessions_remote', 'dev_to_session']);
});

afterEach(() => {
  devWriteTiming.undoMs = 5000;
  vi.unstubAllGlobals();
});

describe('Envoyer à la session', () => {
  it('is hidden on a server without the feature', async () => {
    served(['dev', 'sessions', 'sessions_remote']);
    open(`/pr/${PR}?check=build`);
    await screen.findByRole('heading', { level: 1, name: 'build' });
    expect(screen.queryByRole('button', { name: 'Envoyer à la session' })).toBeNull();
  });

  it('is hidden on a server that lists no features at all', async () => {
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr', 'en'] });
    open(`/run/${RUN}`);
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('button', { name: 'Envoyer à la session' })).toBeNull();
  });

  it('shows the draft of a failed check and sends nothing before the tap, then once', async () => {
    const { calls, user } = open(`/pr/${PR}?check=build`, {
      [`POST ${API}/sessions/remote/draft`]: { body: draft() },
      [`POST ${API}/sessions/remote/send`]: { status: 201, body: command('send') },
    });
    await user.click(await screen.findByRole('button', { name: 'Envoyer à la session' }));
    const sheet = screen.getByRole('dialog', { name: 'Envoyer à la session' });
    await within(sheet).findByText('Session « Fix the importer » sur mac');
    expect(drafts(calls)[0]!.body).toEqual({ about: { kind: 'pr', id: PR }, topic: 'ci', check: 'build' });
    expect(within(sheet).getByRole('textbox', { name: 'Message' })).toHaveValue('CI failed on widgets #412.\n\n> build');
    expect(queued(calls)).toHaveLength(0);

    await user.dblClick(within(sheet).getByRole('button', { name: 'Envoyer' }));
    expect(await within(sheet).findByRole('status')).toHaveTextContent('En file pour mac');
    const sent = queued(calls);
    expect(sent).toHaveLength(1);
    expect(sent[0]!.path).toBe(`${API}/sessions/remote/send`);
    expect(sent[0]!.body).toEqual({ session_id: SESSION, text: 'CI failed on widgets #412.\n\n> build' });
    expect(sent[0]!.headers.get('Idempotency-Key')).toBeTruthy();
  });

  it('keeps one key for a retried send, and sends the edited text', async () => {
    let fail = true;
    const { calls, user } = open(`/run/${RUN}`, {
      [`POST ${API}/sessions/remote/draft`]: { body: draft({ text: 'Run failed.' }) },
      [`POST ${API}/sessions/remote/send`]: () =>
        fail ? { status: 502, body: { detail: 'x', code: 'upstream' } } : { status: 201, body: command('send') },
    });
    await user.click(await screen.findByRole('button', { name: 'Envoyer à la session' }));
    const sheet = screen.getByRole('dialog', { name: 'Envoyer à la session' });
    const box = await within(sheet).findByRole('textbox', { name: 'Message' });
    expect(drafts(calls)[0]!.body).toEqual({ about: { kind: 'build', id: RUN }, topic: 'ci' });
    await user.type(box, ' Look at step 3.');
    await user.click(within(sheet).getByRole('button', { name: 'Envoyer' }));
    await within(sheet).findByRole('alert');
    fail = false;
    await user.click(within(sheet).getByRole('button', { name: 'Envoyer' }));
    await within(sheet).findByRole('status');
    const sent = queued(calls);
    expect(sent).toHaveLength(2);
    expect(sent[1]!.body).toEqual({ session_id: SESSION, text: 'Run failed. Look at step 3.' });
    expect(sent[1]!.headers.get('Idempotency-Key')).toBe(sent[0]!.headers.get('Idempotency-Key'));
  });

  it('starts a session on the branch when the PR has none, from the conflict', async () => {
    const start = { machine: 'mac', repo: 'widgets', branch: 'feat/csv' };
    const { calls, user } = open(`/pr/${CONFLICTED}`, {
      [`POST ${API}/sessions/remote/draft`]: { body: draft({ topic: 'conflict', text: 'Conflict.', session: null, start }) },
      [`POST ${API}/sessions/remote/start`]: { status: 201, body: command('start') },
    });
    await user.click(await screen.findByRole('button', { name: 'Envoyer à la session' }));
    const sheet = screen.getByRole('dialog', { name: 'Envoyer à la session' });
    await within(sheet).findByText('Nouvelle session sur mac dans widgets · feat/csv');
    expect(drafts(calls)[0]!.body).toEqual({ about: { kind: 'pr', id: CONFLICTED }, topic: 'conflict' });
    await user.click(within(sheet).getByRole('button', { name: 'Démarrer la session' }));
    await within(sheet).findByRole('status');
    expect(queued(calls).map((c) => [c.path, c.body])).toEqual([
      [`${API}/sessions/remote/start`, { machine: 'mac', repo: 'widgets', branch: 'feat/csv', text: 'Conflict.' }],
    ]);
  });

  it('sends a review comment by the text the server listed', async () => {
    const { calls, user } = open(`/pr/${PR}`, { [`POST ${API}/sessions/remote/draft`]: { body: draft({ topic: 'comment' }) } });
    const news = await screen.findByRole('region', { name: /Nouveautés/ });
    const buttons = within(news).getAllByRole('button', { name: /^Envoyer le commentaire de/ });
    // jane and bob; the bot's comment has none.
    expect(buttons).toHaveLength(2);
    await user.click(buttons[0]!);
    await waitFor(() => expect(drafts(calls)).toHaveLength(1));
    const comment = devFixtures.dev.prs.find((p) => p.id === PR)!.changes[0]!.text;
    expect(drafts(calls)[0]!.body).toEqual({ about: { kind: 'pr', id: PR }, topic: 'comment', comment });
  });

  it('says why nothing can be sent, and keeps Envoyer off', async () => {
    const { calls, user } = open(`/pr/${PR}?check=build`, {
      [`POST ${API}/sessions/remote/draft`]: { body: draft({ can_send: false, refusal: 'passkey_required' }) },
    });
    await user.click(await screen.findByRole('button', { name: 'Envoyer à la session' }));
    const sheet = screen.getByRole('dialog', { name: 'Envoyer à la session' });
    expect(await within(sheet).findByRole('alert')).toHaveTextContent(
      'Envoyer à une session demande une vérification par clé d’accès sur ce navigateur.',
    );
    expect(within(sheet).getByRole('button', { name: 'Envoyer' })).toBeDisabled();
    expect(queued(calls)).toHaveLength(0);
  });

  it('says when no computer takes sessions', async () => {
    const { user } = open(`/pr/${PR}?check=build`, {
      [`POST ${API}/sessions/remote/draft`]: { body: draft({ session: null, start: null, reason: 'no_computer' }) },
    });
    await user.click(await screen.findByRole('button', { name: 'Envoyer à la session' }));
    const sheet = screen.getByRole('dialog', { name: 'Envoyer à la session' });
    expect(await within(sheet).findByText(/Aucun ordinateur ne prend de session/)).toBeInTheDocument();
    expect(within(sheet).getByRole('button', { name: 'Envoyer' })).toBeDisabled();
  });

  it('tells a queue refusal on send', async () => {
    const { user } = open(`/pr/${PR}?check=build`, {
      [`POST ${API}/sessions/remote/draft`]: { body: draft() },
      [`POST ${API}/sessions/remote/send`]: { status: 409, body: { detail: 'off', code: 'remote_off' } },
    });
    await user.click(await screen.findByRole('button', { name: 'Envoyer à la session' }));
    const sheet = screen.getByRole('dialog', { name: 'Envoyer à la session' });
    await user.click(await within(sheet).findByRole('button', { name: 'Envoyer' }));
    expect(await within(sheet).findByRole('alert')).toHaveTextContent('Cet ordinateur ne prend plus de session depuis l’app');
  });
});
