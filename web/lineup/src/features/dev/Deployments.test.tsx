import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Deployment, Deployments } from '../../api/dev';
import { aboutStore } from '../../shared/assistant';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type FetchCall, type MockRoutes } from '../../test/renderApp';
import { devFixtures } from './testFixtures';
import { devWriteTiming } from './useDev';

const API = '/hub/v1';
const HEAD = 'e'.repeat(40);
const ID = 'd_1a2b3c4d';

const deployment = (over: Partial<Deployment> = {}): Deployment => ({
  id: ID,
  space: 'perso',
  url: 'https://github.com/acme/widgets/actions/runs/4242',
  owner: 'acme',
  repo: 'widgets',
  run: 4242,
  workflow: 'deploy',
  number: 31,
  branch: 'main',
  commit: 'feat: ship it',
  head: HEAD,
  actor: 'ana',
  event: 'push',
  created: '2026-12-12T09:00:00Z',
  can_approve: true,
  environments: [{ id: 7, name: 'production', url: null, can_approve: true, wait_timer: 0, reviewers: ['jane', 'team:ops'] }],
  ...over,
});

const listing = (items: Deployment[], canAct = true): Deployments => ({
  deployments: items,
  can_act: canAct,
  repos: 3,
  errors: [],
  fetched: '2026-12-12T10:00:00Z',
});

function served(features: string[]) {
  aboutStore.set({ assistant_name: 'Sam', languages: ['fr', 'en'], features });
}

function open(path: string, routes: MockRoutes = {}) {
  signIn();
  const calls = mockFetch({
    [`GET ${API}/overview`]: { body: fixtures.overview },
    [`GET ${API}/dev`]: { body: devFixtures.dev },
    [`GET ${API}/dev/deployments`]: { body: listing([deployment()]) },
    ...routes,
  });
  const user = userEvent.setup();
  return { ...renderApp(path), calls, user };
}

const reviews = (calls: FetchCall[]) => calls.filter((c) => c.method === 'POST' && c.path === `${API}/dev/deployments/${ID}/review`);

beforeEach(() => {
  devWriteTiming.undoMs = 0;
  vi.stubGlobal('open', vi.fn());
  served(['dev', 'dev_deployments']);
});

afterEach(() => {
  devWriteTiming.undoMs = 5000;
  vi.unstubAllGlobals();
});

describe('Déploiements en attente', () => {
  it('lists a waiting deployment at the top of Pipelines', async () => {
    open('/run');
    const section = await screen.findByRole('region', { name: 'Déploiements en attente' });
    expect(await within(section).findByText('deploy #31')).toBeInTheDocument();
    expect(within(section).getByText('Attend ta revue')).toBeInTheDocument();
  });

  it('shows nothing on a server without dev_deployments', async () => {
    served(['dev']);
    const { calls } = open('/run');
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('region', { name: 'Déploiements en attente' })).toBeNull();
    expect(calls.some((c) => c.path === `${API}/dev/deployments`)).toBe(false);
  });

  it('approves with a comment after a sheet that names the commit', async () => {
    const { calls, user } = open(`/deployment/${ID}`, {
      [`POST ${API}/dev/deployments/${ID}/review`]: { body: { state: 'approved', environments: [7] } },
    });
    const bar = await screen.findByRole('toolbar');
    await user.click(within(bar).getByRole('button', { name: 'Approuver' }));
    const sheet = screen.getByRole('dialog', { name: 'Approuver le déploiement' });
    expect(within(sheet).getByText(/Approuver widgets · deploy vers production, au commit eeeeeee/)).toBeInTheDocument();
    await user.type(within(sheet).getByRole('textbox', { name: 'Commentaire (facultatif)' }), 'Go.');
    expect(reviews(calls)).toHaveLength(0);
    await user.click(within(sheet).getByRole('button', { name: 'Approuver' }));
    await waitFor(() => expect(reviews(calls)).toHaveLength(1));
    expect(reviews(calls)[0]!.body).toEqual({ head: HEAD, state: 'approved', comment: 'Go.', environments: [7] });
  });

  it('says who may review when the user may not, and offers no approval', async () => {
    const other = deployment({
      can_approve: false,
      environments: [{ id: 7, name: 'production', url: null, can_approve: false, wait_timer: 0, reviewers: ['jane'] }],
    });
    open(`/deployment/${ID}`, { [`GET ${API}/dev/deployments`]: { body: listing([other]) } });
    expect((await screen.findAllByText('Attend la revue de jane')).length).toBeGreaterThan(0);
    const bar = screen.getByRole('toolbar');
    expect(within(bar).queryByRole('button', { name: 'Approuver' })).toBeNull();
  });

  it('says plainly when GitHub refused the reviewer', async () => {
    const { user } = open(`/deployment/${ID}`, {
      [`POST ${API}/dev/deployments/${ID}/review`]: {
        status: 409,
        body: { detail: 'Only the reviewers these environments name may review them.', code: 'host_refused' },
      },
    });
    await user.click(within(await screen.findByRole('toolbar')).getByRole('button', { name: 'Approuver' }));
    const sheet = screen.getByRole('dialog', { name: 'Approuver le déploiement' });
    await user.click(within(sheet).getByRole('button', { name: 'Approuver' }));
    expect(await within(sheet).findByRole('alert')).toHaveTextContent('Only the reviewers');
  });
});
