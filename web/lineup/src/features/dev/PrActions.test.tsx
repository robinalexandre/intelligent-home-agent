import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Conversation } from '../../api/dev';
import { aboutStore } from '../../shared/assistant';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type FetchCall, type MockRoutes } from '../../test/renderApp';
import { threadsOf } from './PrConversation';
import { devFixtures } from './testFixtures';
import { devWriteTiming } from './useDev';

const PR = 'widgets-412-117f2240';
const API = '/hub/v1';
const HEAD = 'c'.repeat(40);

const talk = (over: Partial<Conversation> = {}): Conversation => ({
  head: HEAD,
  state: 'open',
  draft: false,
  author: 'ana',
  me: 'ana',
  can_act: true,
  truncated: false,
  fetched: '2026-12-12T10:00:00Z',
  comments: [
    {
      id: 'issue/1',
      kind: 'issue',
      author: 'jane',
      bot: false,
      text: 'Looks good',
      at: '2026-12-12T09:00:00Z',
      url: null,
      file: null,
      line: null,
      start_line: null,
      side: null,
      reply_to: null,
      outdated: false,
      reactions: { '+1': 2 },
    },
    {
      id: 'review/7',
      kind: 'review',
      author: 'bob',
      bot: false,
      text: 'Rename this.',
      at: '2026-12-12T09:30:00Z',
      url: null,
      file: 'src/a.py',
      line: 12,
      start_line: null,
      side: 'RIGHT',
      reply_to: null,
      outdated: false,
      reactions: {},
    },
    {
      id: 'review/8',
      kind: 'review',
      author: 'ana',
      bot: false,
      text: 'Done.',
      at: '2026-12-12T09:40:00Z',
      url: null,
      file: 'src/a.py',
      line: 12,
      start_line: null,
      side: 'RIGHT',
      reply_to: 'review/7',
      outdated: false,
      reactions: {},
    },
  ],
  ...over,
});

function served(features: string[]) {
  aboutStore.set({ assistant_name: 'Sam', languages: ['fr', 'en'], features });
}

function open(path: string, routes: MockRoutes = {}) {
  signIn();
  const calls = mockFetch({
    [`GET ${API}/overview`]: { body: fixtures.overview },
    [`GET ${API}/dev`]: { body: devFixtures.dev },
    [`GET ${API}/dev/prs/${PR}/conversation`]: { body: talk() },
    ...routes,
  });
  const user = userEvent.setup();
  return { ...renderApp(path), calls, user };
}

const writes = (calls: FetchCall[]) => calls.filter((c) => c.method === 'POST' && c.path.startsWith(`${API}/dev/prs/${PR}/`));

beforeEach(() => {
  devWriteTiming.undoMs = 0;
  vi.stubGlobal('open', vi.fn());
  served(['dev', 'dev_pr_actions']);
});

afterEach(() => {
  devWriteTiming.undoMs = 5000;
  vi.unstubAllGlobals();
});

describe('Conversation et actions de PR', () => {
  it('groups a review thread with its replies', () => {
    expect(threadsOf(talk().comments).map((t) => t.map((c) => c.id))).toEqual([['issue/1'], ['review/7', 'review/8']]);
  });

  it('is hidden on a server without dev_pr_actions', async () => {
    served(['dev']);
    open(`/pr/${PR}`);
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('region', { name: /^Conversation/ })).toBeNull();
  });

  it('replies in a review thread with the head shown, only on Publier', async () => {
    const { calls, user } = open(`/pr/${PR}`, {
      [`POST ${API}/dev/prs/${PR}/comments`]: { status: 201, body: { comment: null } },
    });
    const section = await screen.findByRole('region', { name: /^Conversation/ });
    await within(section).findByText('Rename this.');
    await user.click(within(section).getByRole('button', { name: 'Répondre' }));
    const sheet = screen.getByRole('dialog', { name: 'Répondre sur GitHub' });
    await user.type(within(sheet).getByRole('textbox', { name: 'Commentaire' }), 'Fixed.');
    expect(writes(calls)).toHaveLength(0);
    await user.click(within(sheet).getByRole('button', { name: 'Publier' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]!.body).toEqual({ head: HEAD, reply_to: 'review/7', text: 'Fixed.' });
  });

  it('reacts to a comment', async () => {
    const { calls, user } = open(`/pr/${PR}`, {
      [`POST ${API}/dev/prs/${PR}/reactions`]: { status: 201, body: { reaction: { on: 'issue/1', content: 'rocket' } } },
    });
    const section = await screen.findByRole('region', { name: /^Conversation/ });
    await user.click(await within(section).findByRole('button', { name: 'Réagir au commentaire de jane' }));
    await user.click(within(section).getByRole('button', { name: 'Fusée' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]!.body).toEqual({ head: HEAD, on: 'issue/1', content: 'rocket' });
  });

  it('closes the PR after a confirmation that names the commit', async () => {
    const { calls, user } = open(`/pr/${PR}`, {
      [`POST ${API}/dev/prs/${PR}/state`]: { body: { pr: devFixtures.dev.prs.find((p) => p.id === PR) } },
    });
    const section = await screen.findByRole('region', { name: /^Conversation/ });
    await within(section).findByText('Looks good');
    const bar = screen.getByRole('toolbar');
    await user.click(within(bar).getByRole('button', { name: 'Plus' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Fermer la PR' }));
    const dialog = screen.getByRole('alertdialog', { name: /Fermer widgets #412 sans la fusionner, au commit ccccccc/ });
    expect(writes(calls)).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Fermer la PR' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]!.body).toEqual({ head: HEAD, state: 'closed' });
  });

  it('says a push in between refused the comment', async () => {
    const { user } = open(`/pr/${PR}`, {
      [`POST ${API}/dev/prs/${PR}/comments`]: { status: 409, body: { detail: 'moved', code: 'head_moved' } },
    });
    const section = await screen.findByRole('region', { name: /^Conversation/ });
    await user.click(await within(section).findByRole('button', { name: 'Commenter' }));
    const sheet = screen.getByRole('dialog', { name: 'Commenter sur GitHub' });
    await user.type(within(sheet).getByRole('textbox', { name: 'Commentaire' }), 'Hi');
    await user.click(within(sheet).getByRole('button', { name: 'Publier' }));
    expect(await within(sheet).findByRole('alert')).toHaveTextContent('La PR a reçu un push entre-temps');
  });

  it('shows the conversation read-only without the actions switch', async () => {
    open(`/pr/${PR}`, { [`GET ${API}/dev/prs/${PR}/conversation`]: { body: talk({ can_act: false }) } });
    const section = await screen.findByRole('region', { name: /^Conversation/ });
    await within(section).findByText(/Lecture seule/);
    expect(within(section).queryByRole('button', { name: 'Répondre' })).toBeNull();
  });
});
