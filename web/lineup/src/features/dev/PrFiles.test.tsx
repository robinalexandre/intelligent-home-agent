import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PullRequestFiles } from '../../api/dev';
import { aboutStore } from '../../shared/assistant';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type FetchCall, type MockRoutes } from '../../test/renderApp';
import { numberedLines } from './PullRequestFiles';
import { devFixtures } from './testFixtures';
import { devWriteTiming } from './useDev';

const PR = 'widgets-412-117f2240';
const API = '/hub/v1';
const HEAD = 'a'.repeat(40);
const SESSION = '3f2a6c1e-0b7d-4c2a-9e51-2a7f0c9d1b42';

const files: PullRequestFiles = {
  head: HEAD,
  base: 'main',
  changed_files: 2,
  truncated: false,
  fetched: '2026-12-12T10:00:00Z',
  files: [
    {
      path: 'src/app.py',
      previous_path: null,
      status: 'modified',
      additions: 2,
      deletions: 1,
      no_patch: false,
      truncated: false,
      hunks: [
        {
          index: 0,
          old_start: 10,
          old_lines: 3,
          new_start: 10,
          new_lines: 4,
          section: 'def main():',
          lines: [' import os', '-x = 1', '+x = 2', '+y = 3', ' print(x)'],
        },
      ],
    },
    { path: 'logo.png', previous_path: null, status: 'added', additions: 0, deletions: 0, no_patch: true, truncated: false, hunks: [] },
  ],
};

const draft = {
  topic: 'hunk',
  text: 'A question about a change in widgets #412.',
  repo: 'widgets',
  branch: 'fix/importer/paris-dates',
  session: {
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
  },
  start: null,
  reason: null,
  can_send: true,
  refusal: null,
  permission_mode: 'plan',
};

function served(features: string[]) {
  aboutStore.set({ assistant_name: 'Sam', languages: ['fr', 'en'], features });
}

function open(path: string, routes: MockRoutes = {}) {
  signIn();
  const calls = mockFetch({
    [`GET ${API}/overview`]: { body: fixtures.overview },
    [`GET ${API}/dev`]: { body: devFixtures.dev },
    [`GET ${API}/dev/prs/${PR}/files`]: { body: files },
    ...routes,
  });
  const user = userEvent.setup();
  return { ...renderApp(path), calls, user };
}

const drafts = (calls: FetchCall[]) => calls.filter((c) => c.path === `${API}/sessions/remote/draft`);
const sends = (calls: FetchCall[]) => calls.filter((c) => c.path === `${API}/sessions/remote/send`);

beforeEach(() => {
  devWriteTiming.undoMs = 0;
  vi.stubGlobal('open', vi.fn());
  served(['dev', 'dev_pr_files', 'sessions', 'sessions_remote', 'dev_to_session']);
});

afterEach(() => {
  devWriteTiming.undoMs = 5000;
  vi.unstubAllGlobals();
});

describe('Fichiers modifiés', () => {
  it('numbers each line from its hunk header', () => {
    const lines = numberedLines(files.files[0]!.hunks[0]!);
    expect(lines.map((l) => [l.kind, l.old, l.new])).toEqual([
      ['context', 10, 10],
      ['del', 11, null],
      ['add', null, 11],
      ['add', null, 12],
      ['context', 12, 13],
    ]);
  });

  it('is offered on the PR only when the server lists dev_pr_files', async () => {
    served(['dev', 'sessions', 'sessions_remote', 'dev_to_session']);
    open(`/pr/${PR}`);
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('link', { name: /Voir les fichiers modifiés/ })).toBeNull();
  });

  it('shows the hunks, and no question without dev_to_session', async () => {
    served(['dev', 'dev_pr_files']);
    const { user } = open(`/pr/${PR}`);
    await user.click(await screen.findByRole('link', { name: /Voir les fichiers modifiés/ }));
    expect(await screen.findByText('2 fichiers · commit aaaaaaa')).toBeInTheDocument();
    expect(screen.getByText(/^Ligne 11 ajoutée/)).toBeInTheDocument();
    expect(screen.getByText('Pas de diff à afficher (fichier binaire ou trop gros).')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Expliquer' })).toBeNull();
  });

  it('asks the session about a hunk in plan mode, only on the tap', async () => {
    const { calls, user } = open(`/pr/${PR}?files=1`, {
      [`POST ${API}/sessions/remote/draft`]: { body: draft },
      [`POST ${API}/sessions/remote/send`]: {
        status: 201,
        body: { command: { id: 'rc_0123456789abcdef', machine: 'mac', kind: 'send', session_id: SESSION, state: 'queued' } },
      },
    });
    await user.click(await screen.findByRole('button', { name: /Poser une question à la session sur src\/app.py/ }));
    const ask = screen.getByRole('dialog', { name: 'Demander à la session' });
    await user.type(within(ask).getByRole('textbox', { name: 'Ta question' }), 'Pourquoi 2 ?');
    await user.click(within(ask).getByRole('button', { name: 'Préparer le message' }));

    const sheet = await screen.findByRole('dialog', { name: 'Envoyer à la session' });
    await within(sheet).findByText('Session « Fix the importer » sur mac');
    expect(within(sheet).getByText(/Envoyé en mode plan/)).toBeInTheDocument();
    expect(drafts(calls)[0]!.body).toEqual({
      about: { kind: 'pr', id: PR },
      topic: 'hunk',
      hunk: { path: 'src/app.py', index: 0, head: HEAD },
      question: 'Pourquoi 2 ?',
    });
    expect(sends(calls)).toHaveLength(0);
    await user.click(within(sheet).getByRole('button', { name: 'Envoyer' }));
    await within(sheet).findByRole('status');
    expect(sends(calls)[0]!.body).toEqual({ session_id: SESSION, text: draft.text, permission_mode: 'plan' });
  });

  it('says the PR moved when its head changed since the files were read', async () => {
    const { user } = open(`/pr/${PR}?files=1`, {
      [`POST ${API}/sessions/remote/draft`]: { status: 409, body: { detail: 'moved', code: 'head_moved' } },
    });
    await user.click(await screen.findByRole('button', { name: /Demander à la session d’expliquer src\/app.py/ }));
    const sheet = await screen.findByRole('dialog', { name: 'Envoyer à la session' });
    await waitFor(() => expect(within(sheet).getByText(/La PR a reçu un push depuis/)).toBeInTheDocument());
  });
});
