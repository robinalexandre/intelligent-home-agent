import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';

afterEach(() => {
  vi.unstubAllGlobals();
});

interface Lists {
  pro_groups: string[];
  timezone: string;
  pro_hosts?: string[];
  pro_repos?: string[];
  pro_machines?: string[];
}

function open(routes: MockRoutes) {
  signIn();
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: ['devices', 'settings'] } },
    ...routes,
  });
  renderApp('/settings');
  return calls;
}

function hubKeeping(start: Lists): MockRoutes {
  let state = start;
  return {
    'GET /hub/v1/settings': () => ({ body: state }),
    'PUT /hub/v1/settings': (init) => {
      state = { ...state, ...(JSON.parse(String(init.body)) as Partial<Lists>) };
      return { body: state };
    },
  };
}

const START: Lists = { pro_groups: ['work'], timezone: 'Europe/Paris', pro_hosts: ['intranet.acme.fr'], pro_repos: [], pro_machines: [] };

describe('Réglages › Travail confidentiel', () => {
  it('shows the three lists with their help', async () => {
    open(hubKeeping(START));
    expect(await screen.findByRole('heading', { name: 'Travail confidentiel' })).toBeInTheDocument();
    expect(screen.getByText('intranet.acme.fr')).toBeInTheDocument();
    expect(screen.getByText(/Un dépôt au format propriétaire\/nom/)).toBeInTheDocument();
    expect(screen.getByText(/Le nom d’un ordinateur/)).toBeInTheDocument();
  });

  it('adds a repository and removes a site, each saved on its own list', async () => {
    const calls = open(hubKeeping(START));
    await userEvent.type(await screen.findByLabelText('Dépôts'), 'acme/api{Enter}');
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ pro_repos: ['acme/api'] }));
    expect(await screen.findByText('acme/api')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Retirer intranet.acme.fr' }));
    await waitFor(() => expect(calls.filter((c) => c.method === 'PUT').at(-1)?.body).toEqual({ pro_hosts: [] }));
    expect(screen.queryByText('intranet.acme.fr')).toBeNull();
  });

  it('says so when the hub refuses a name', async () => {
    open({
      'GET /hub/v1/settings': { body: START },
      'PUT /hub/v1/settings': { status: 422, body: { detail: 'No.', code: 'invalid', field: 'pro_repos' } },
    });
    await userEvent.type(await screen.findByLabelText('Dépôts'), 'nope{Enter}');
    expect(await screen.findByText(/Le hub a refusé ce nom/)).toBeInTheDocument();
  });

  it('stays hidden on a hub that does not answer the lists', async () => {
    open({ 'GET /hub/v1/settings': { body: { pro_groups: ['work'], timezone: 'Europe/Paris' } } });
    await screen.findByRole('heading', { name: 'Réglages' });
    expect(screen.queryByRole('heading', { name: 'Travail confidentiel' })).toBeNull();
  });
});
