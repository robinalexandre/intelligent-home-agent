import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { FeatureState } from '../../api/features';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn } from '../../test/renderApp';

afterEach(() => {
  vi.unstubAllGlobals();
});

const BASE = ['devices', 'settings', 'reminders'];

function browserRow(): FeatureState {
  return {
    name: 'browser',
    label: 'Navigateur à distance',
    setting: 'BROWSER_CDP_HOST',
    on: true,
    default: true,
    served: true,
    switchable: true,
    missing: null,
    restart_needed: false,
  };
}

type Field = { field: string | null; origin: string | null; site: string | null; in_frame: boolean; vaults: string[] };

function hub(options: { features?: string[]; field?: () => Field; fill?: (body: unknown) => { status?: number; body: unknown } } = {}) {
  const field = options.field ?? (() => ({ field: 'username', origin: 'https://www.example.com', site: 'example.com', in_frame: false, vaults: [] }));
  return mockFetch({
    'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: options.features ?? [...BASE, 'password_fill'] } },
    'GET /hub/v1/features': { body: { features: [browserRow()] } },
    'GET /hub/v1/browser/login-field': () => ({ body: field() }),
    'POST /hub/v1/browser/fill': (init) => (options.fill ?? (() => ({ body: { status: 'filled', filled: ['username', 'password'] } })))(JSON.parse(String(init.body))),
    'POST /hub/v1/browser/vault-fill': { body: { status: 'filled', filled: ['username', 'password'], vault: 'bitwarden' } },
  });
}

async function openSheet() {
  await userEvent.click(await screen.findByRole('button', { name: 'Remplir depuis mes mots de passe' }));
  return screen.findByRole('dialog', { name: 'Remplir depuis mes mots de passe' });
}

describe('the vaults on the Features screen', () => {
  it('lists Bitwarden and 1Password in the web group, off, each with its sheet', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: BASE } },
      'GET /hub/v1/features': { body: fixtures.features },
    });
    renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: /Le web/ }));
    const web = screen.getByRole('region', { name: 'Le web' });
    for (const label of ['Coffre Bitwarden pour les connexions', 'Coffre 1Password pour les connexions']) {
      expect(within(web).getByRole('switch', { name: label })).not.toBeChecked();
      expect(within(web).getByRole('button', { name: `Configurer ${label}` })).toBeInTheDocument();
    }
    expect(within(web).getByText('Connexions depuis tes mots de passe')).toBeInTheDocument();
  });
});

describe('fill a login in the remote browser', () => {
  it('shows the site, sends the origin seen when it opened, and clears the fields', async () => {
    signIn();
    let origin = 'https://www.example.com';
    let sent: unknown = null;
    const calls = hub({
      field: () => ({ field: 'password', origin, site: 'example.com', in_frame: false, vaults: [] }),
      fill: (body) => {
        sent = body;
        return { body: { status: 'filled', filled: ['username', 'password'] } };
      },
    });
    renderApp('/settings/features');
    const sheet = await openSheet();
    expect(within(sheet).getByTestId('fill-site')).toHaveTextContent('Tu te connectes à example.com');
    expect(within(sheet).getByText(/^Page\s: https:\/\/www\.example\.com$/)).toBeInTheDocument();
    const user = within(sheet).getByLabelText('Identifiant');
    const pass = within(sheet).getByLabelText('Mot de passe');
    expect(user).toHaveAttribute('autocomplete', 'username');
    expect(pass).toHaveAttribute('autocomplete', 'current-password');
    expect(pass).toHaveAttribute('type', 'password');
    // The page moves on after the sheet opened: the origin sent stays the one the user saw.
    origin = 'https://evil.example.net';
    await userEvent.type(user, 'sam@example.com');
    await userEvent.type(pass, 'correct horse');
    await userEvent.click(within(sheet).getByRole('button', { name: 'Remplir' }));
    await waitFor(() => expect(sent).toEqual({ origin: 'https://www.example.com', username: 'sam@example.com', password: 'correct horse' }));
    expect(await screen.findByText('Rempli dans la page du navigateur.')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(calls.filter((c) => c.path.startsWith('/hub/v1/browser/fill'))).toHaveLength(1);
    // Nothing kept on the device.
    expect(JSON.stringify({ ...window.localStorage })).not.toContain('correct horse');
    expect(JSON.stringify({ ...window.sessionStorage })).not.toContain('correct horse');
  });

  it('says the page changed site, with the fields already emptied', async () => {
    signIn();
    hub({ fill: () => ({ status: 409, body: { code: 'origin_changed', detail: 'The page is now on another site.' } }) });
    renderApp('/settings/features');
    const sheet = await openSheet();
    const pass = within(sheet).getByLabelText('Mot de passe');
    await userEvent.type(pass, 'correct horse');
    await userEvent.click(within(sheet).getByRole('button', { name: 'Remplir' }));
    expect(await within(sheet).findByText(/La page a changé de site depuis l’ouverture/)).toBeInTheDocument();
    expect(pass).toHaveValue('');
    expect(within(sheet).getByLabelText('Identifiant')).toHaveValue('');
  });

  it('asks to tap the login field when none is focused', async () => {
    signIn();
    const calls = hub({ field: () => ({ field: null, origin: 'https://www.example.com', site: 'example.com', in_frame: false, vaults: [] }) });
    renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: 'Remplir depuis mes mots de passe' }));
    expect(await screen.findByText(/Aucun champ de connexion sur la page du navigateur à distance.+ouvre d’abord la page de connexion du site/)).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
  });

  it('opens straight on the code step when the page already asks a code', async () => {
    signIn();
    let sent: unknown = null;
    hub({
      field: () => ({ field: null, code: true, origin: 'https://www.example.com', site: 'example.com', in_frame: false, vaults: [] }) as unknown as Field,
      fill: (body) => {
        sent = body;
        return { body: { status: 'filled', filled: ['code'], code_step: true } };
      },
    });
    renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: 'Remplir depuis mes mots de passe' }));
    const step = await screen.findByRole('dialog', { name: 'Saisir le code' });
    await userEvent.type(within(step).getByLabelText('Code'), '123456');
    await userEvent.click(within(step).getByRole('button', { name: 'Envoyer le code' }));
    await waitFor(() => expect(sent).toEqual({ origin: 'https://www.example.com', code: '123456', submit: true }));
  });

  it('is hidden on a hub without the feature', async () => {
    signIn();
    const calls = hub({ features: BASE });
    renderApp('/settings/features');
    expect(await screen.findByRole('button', { name: 'Ouvrir le navigateur' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remplir depuis mes mots de passe' })).toBeNull();
    expect(calls.some((c) => c.path.startsWith('/hub/v1/browser/login-field'))).toBe(false);
  });

  it('offers the vault only when the hub lists one, and sends no value with it', async () => {
    signIn();
    let vaults: string[] = [];
    const calls = hub({ field: () => ({ field: 'username', origin: 'https://www.example.com', site: 'example.com', in_frame: false, vaults }) });
    renderApp('/settings/features');
    let sheet = await openSheet();
    expect(within(sheet).queryByRole('button', { name: /Remplir depuis Bitwarden/ })).toBeNull();
    await userEvent.click(within(sheet).getByRole('button', { name: 'Annuler' }));
    vaults = ['bitwarden'];
    sheet = await openSheet();
    await userEvent.click(within(sheet).getByRole('button', { name: 'Remplir depuis Bitwarden' }));
    await waitFor(() => expect(calls.some((c) => c.path.startsWith('/hub/v1/browser/vault-fill'))).toBe(true));
    expect(calls.find((c) => c.path.startsWith('/hub/v1/browser/vault-fill'))?.body).toEqual({ origin: 'https://www.example.com' });
    expect(await screen.findByText('Rempli dans la page du navigateur.')).toBeInTheDocument();
  });
});
