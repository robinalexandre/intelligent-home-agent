import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { BrowserExits } from '../../api/browserExits';
import type { FeatureState } from '../../api/features';
import { inEnglish } from '../../test/english';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';

afterEach(() => {
  vi.unstubAllGlobals();
});

const ALL = ['devices', 'settings'];

const browser: FeatureState = {
  name: 'browser',
  label: 'Navigateur à distance',
  setting: 'BROWSER',
  on: true,
  default: true,
  served: true,
  switchable: true,
  missing: null,
  restart_needed: false,
};

function exits(extra: Partial<BrowserExits> = {}): BrowserExits {
  return {
    exits: [
      { id: 'direct', kind: 'direct' },
      { id: 'vpn', kind: 'vpn', country: 'France' },
      { id: 'home', kind: 'home', node: '100.64.0.7' },
    ],
    rules: [
      { domain: 'shop.example', exit: 'vpn' },
      { domain: 'bank.example', exit: 'home' },
    ],
    available: ['home', 'vpn'],
    nodes: [
      { id: '100.64.0.7', name: 'pi', os: 'linux', online: true, selected: true, type: 'kernel' },
      { id: '100.64.0.9', name: 'living-room-tv', os: 'tvOS', online: true, selected: false, type: 'userspace' },
    ],
    ...extra,
  };
}

function open(routes: MockRoutes) {
  signIn();
  return mockFetch({
    'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: ALL } },
    'GET /hub/v1/features': { body: { features: [browser] } },
    ...routes,
  });
}

describe('Réglages › Fonctionnalités › Sorties du navigateur', () => {
  it('lists the exits, every exit node with its type, and the rules', async () => {
    open({ 'GET /hub/v1/browser/exits': { body: exits() } });
    renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: 'Sorties du navigateur' }));
    const dialog = await screen.findByRole('dialog', { name: 'Sorties du navigateur' });
    expect(within(dialog).getByLabelText('Pays du VPN')).toHaveValue('France');
    expect(within(dialog).getByRole('radio', { name: /pi/ })).toBeChecked();
    expect(within(dialog).getByText(/Nœud Linux en mode noyau/)).toBeInTheDocument();
    expect(within(dialog).getByRole('radio', { name: /living-room-tv/ })).not.toBeChecked();
    expect(within(dialog).getByText(/déclencher un contrôle anti-robots/)).toBeInTheDocument();
    expect(within(dialog).getByTestId('rule-shop.example')).toBeInTheDocument();
    expect(within(dialog).getByRole('combobox', { name: 'Sortie de bank.example' })).toHaveValue('home');
  });

  it('saves the edited exits and rules', async () => {
    let state = exits();
    const calls = open({
      'GET /hub/v1/browser/exits': () => ({ body: state }),
      'PUT /hub/v1/browser/exits': (init) => {
        const sent = JSON.parse(String(init.body)) as Pick<BrowserExits, 'exits' | 'rules'>;
        state = { ...state, ...sent };
        return { body: state };
      },
    });
    renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: 'Sorties du navigateur' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('radio', { name: /living-room-tv/ }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Retirer la règle de shop.example' }));
    await userEvent.type(within(dialog).getByLabelText('Site'), ' News.Example. ');
    await userEvent.selectOptions(within(dialog).getByLabelText('Passe par'), 'vpn');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Ajouter la règle' }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
      exits: [
        { id: 'direct', kind: 'direct' },
        { id: 'vpn', kind: 'vpn', country: 'France' },
        { id: 'home', kind: 'home', node: '100.64.0.9' },
      ],
      rules: [
        { domain: 'bank.example', exit: 'home' },
        { domain: 'news.example', exit: 'vpn' },
      ],
    });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('drops the rules of an exit that is turned off', async () => {
    const calls = open({
      'GET /hub/v1/browser/exits': { body: exits() },
      'PUT /hub/v1/browser/exits': { body: exits() },
    });
    renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: 'Sorties du navigateur' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('switch', { name: 'Connexion de chez toi' }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    const body = calls.find((c) => c.method === 'PUT')?.body as BrowserExits;
    expect(body.exits.map((e) => e.kind)).toEqual(['direct', 'vpn']);
    expect(body.rules).toEqual([{ domain: 'shop.example', exit: 'vpn' }]);
  });

  it('says so when the tailnet cannot be listed, and shows the hub’s refusal', async () => {
    open({
      'GET /hub/v1/browser/exits': { body: exits({ nodes: null }) },
      'PUT /hub/v1/browser/exits': { status: 422, body: { code: 'invalid', detail: 'one VPN exit at most', field: 'exits' } },
    });
    renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: 'Sorties du navigateur' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/ne répond pas/)).toBeInTheDocument();
    expect(within(dialog).queryByRole('radio')).toBeNull();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));
    expect(await within(dialog).findByText('one VPN exit at most')).toBeInTheDocument();
  });

  it('shows nothing on a server without the exits (404)', async () => {
    const calls = open({});
    renderApp('/settings/features');
    expect(await screen.findByRole('button', { name: 'Ouvrir le navigateur' })).toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.path === '/hub/v1/browser/exits')).toBe(true));
    expect(screen.queryByRole('button', { name: 'Sorties du navigateur' })).toBeNull();
  });

  it('speaks English', async () => {
    inEnglish();
    open({ 'GET /hub/v1/browser/exits': { body: exits() } });
    renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: 'Browser exits' }));
    const dialog = await screen.findByRole('dialog', { name: 'Browser exits' });
    expect(within(dialog).getByText(/can trip bot checks/)).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Add the rule' })).toBeInTheDocument();
  });
});
