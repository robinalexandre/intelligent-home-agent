import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { browser, readAccounts, readFlow } from '../../api/accounts';
import { aboutStore } from '../../shared/assistant';
import { clone, fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';

const NOW = new Date('2026-11-26T14:35:00Z');
const SECRET = 'abcd-efgh-ijkl-mnop';

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  aboutStore.set({ assistant_name: 'Sam', languages: ['fr', 'en'] });
});

function open(routes: MockRoutes = {}, path = '/settings/accounts') {
  signIn();
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/accounts': { body: fixtures.accounts },
    ...routes,
  });
  return { ...renderApp(path), calls };
}

const writes = (calls: ReturnType<typeof mockFetch>) => calls.filter((call) => call.method !== 'GET');
const card = (id: string) => screen.getByTestId(`account-${id}`);
const toastText = () => document.querySelector('.toast-region')?.textContent ?? '';
const [icloud, google, shop] = fixtures.accounts.accounts;

describe('Accounts', () => {
  it('lists every account with its services, calendars and state', async () => {
    open();
    expect(await screen.findByRole('heading', { level: 1, name: 'Comptes' })).toBeInTheDocument();
    await screen.findByTestId(`account-${icloud!.id}`);

    const home = card(icloud!.id);
    expect(home.textContent).toContain('Perso');
    expect(home.textContent).toContain('iCloud · sam@example.com');
    expect(home.textContent).toContain('Connecté');
    expect(home.textContent).toContain('Réglé sur le serveur');
    expect(within(home).getByRole('switch', { name: 'Mails' })).toBeChecked();
    expect(within(home).getByRole('switch', { name: 'Contacts et anniversaires' })).toBeChecked();
    const work = screen.getByTestId(`calendar-${icloud!.id}-work`);
    expect(within(work).getByRole('checkbox', { name: 'Afficher' })).toBeChecked();
    expect(within(work).getByRole('checkbox', { name: 'Écrire' })).not.toBeChecked();
    expect(within(screen.getByTestId(`calendar-${icloud!.id}-home`)).getByRole('radio', { name: 'Par défaut' })).toBeChecked();
    // A calendar the provider does not let write into cannot be ticked for it.
    expect(within(screen.getByTestId(`calendar-${icloud!.id}-holidays`)).getByRole('checkbox', { name: 'Écrire' })).toBeDisabled();

    expect(card(google!.id).textContent).toContain('En pause');
    expect(within(card(google!.id)).getByRole('button', { name: 'Reprendre · Agenda' })).toBeInTheDocument();
    expect(card(shop!.id).textContent).toContain('Le serveur a refusé la connexion.');
    expect(within(card(shop!.id)).getByRole('switch', { name: 'Compte actif' })).not.toBeChecked();
    // Each mailbox's send switch, with why one can't send whatever it says.
    expect(within(home).getByRole('switch', { name: 'Envoyer après ton accord' })).toBeChecked();
    expect(within(card(shop!.id)).getByRole('switch', { name: 'Envoyer après ton accord' })).not.toBeChecked();
    expect(card(shop!.id).textContent).toContain('Il faut "write": true pour cette boîte.');
    // A Google sign-in gives the calendar only: Gmail stays on an app password.
    expect(within(card(google!.id)).queryByRole('switch', { name: 'Mails' })).toBeNull();
  });

  it('hides the send switch while the server cannot send', async () => {
    const page = clone(fixtures.accounts);
    for (const account of page.accounts) {
      if (account.services.mail) Object.assign(account.services.mail, { send: false, send_available: false, send_why: null });
    }
    open({ 'GET /hub/v1/accounts': { body: page } });
    await screen.findByTestId(`account-${icloud!.id}`);
    expect(screen.queryByRole('switch', { name: 'Envoyer après ton accord' })).toBeNull();
  });

  it('turns sending off for one mailbox', async () => {
    const off = clone(icloud!);
    off.services.mail!.send = false;
    const { calls } = open({ [`PATCH /hub/v1/accounts/${icloud!.id}`]: { body: { account: off } } });
    await screen.findByTestId(`account-${icloud!.id}`);
    await userEvent.click(within(card(icloud!.id)).getByRole('switch', { name: 'Envoyer après ton accord' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]!.body).toEqual({ services: { mail: { send: false } } });
    await waitFor(() => expect(within(card(icloud!.id)).getByRole('switch', { name: 'Envoyer après ton accord' })).not.toBeChecked());
  });

  it('sends to the Apple app for Google’s sign-in when the hub has no web client', async () => {
    const page = clone(fixtures.accounts);
    const google = page.providers.find((p: { id: string }) => p.id === 'google')!;
    google.oauth = { kind: 'pkce', app: null, web: false };
    open({ 'GET /hub/v1/accounts': { body: page } });
    await userEvent.click(await screen.findByRole('button', { name: 'Ajouter un compte' }));
    await userEvent.click(screen.getByRole('button', { name: /^Google/ }));
    expect(screen.getByText(/connecte-toi depuis l’app iPhone ou Mac/)).toBeInTheDocument();
    expect(screen.queryByRole('radio', { name: 'Se connecter avec Google' })).toBeNull();
    // Mail with an app password is still offered here.
    expect(screen.getByRole('checkbox', { name: 'Mails' })).toBeChecked();
    expect(screen.queryByRole('checkbox', { name: 'Agenda' })).toBeNull();
  });

  it('pauses an account, ticks a calendar for writing, and removes an account after asking', async () => {
    const paused = { account: { ...clone(icloud!), paused: true, status: 'paused' } };
    const { calls } = open({
      [`PATCH /hub/v1/accounts/${icloud!.id}`]: (init) => {
        const body = JSON.parse(String(init.body));
        return { body: body.paused === true ? paused : { account: icloud } };
      },
      [`DELETE /hub/v1/accounts/${shop!.id}`]: { status: 204 },
    });
    await screen.findByTestId(`account-${icloud!.id}`);

    await userEvent.click(within(card(icloud!.id)).getByRole('switch', { name: 'Compte actif' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({ method: 'PATCH', body: { paused: true } });
    await waitFor(() => expect(card(icloud!.id).textContent).toMatch(/En pause.: rien n’est lu/));

    await userEvent.click(within(screen.getByTestId(`calendar-${icloud!.id}-work`)).getByRole('checkbox', { name: 'Écrire' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(2));
    expect(writes(calls)[1]!.body).toEqual({ services: { calendar: { calendars: [{ id: 'work', write: true }] } } });

    await userEvent.click(within(card(shop!.id)).getByRole('button', { name: 'Retirer' }));
    const dialog = await screen.findByRole('alertdialog');
    expect(dialog.textContent).toContain('Retirer « Boutique »');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Annuler' }));
    expect(writes(calls)).toHaveLength(2);
    await userEvent.click(within(card(shop!.id)).getByRole('button', { name: 'Retirer' }));
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Retirer' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(3));
    expect(writes(calls)[2]).toMatchObject({ method: 'DELETE', path: `/hub/v1/accounts/${shop!.id}` });
    await waitFor(() => expect(screen.queryByTestId(`account-${shop!.id}`)).toBeNull());
    expect(toastText()).toContain('Compte retiré');
  });

  it('adds an account with an app password, sent once and never kept', async () => {
    const { calls } = open({ 'POST /hub/v1/accounts': { status: 201, body: fixtures.accountsAdded } });
    await userEvent.click(await screen.findByRole('button', { name: 'Ajouter un compte' }));
    await userEvent.click(screen.getByRole('button', { name: /^Fastmail/ }));
    await userEvent.click(screen.getByRole('checkbox', { name: 'Contacts et anniversaires' }));
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Accès · Agenda' }), 'write');
    await userEvent.click(screen.getByRole('button', { name: 'Continuer' }));

    expect(screen.getByRole('link', { name: 'Créer un mot de passe d’application' })).toHaveAttribute(
      'href',
      'https://app.fastmail.com/settings/security/apps',
    );
    await userEvent.type(screen.getByLabelText('Adresse e-mail'), 'kim@example.net');
    await userEvent.type(screen.getByLabelText('Mot de passe d’application'), SECRET);
    await userEvent.click(screen.getByRole('button', { name: 'Connecter' }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    const [sent] = writes(calls);
    expect(sent).toMatchObject({
      method: 'POST',
      path: '/hub/v1/accounts',
      body: {
        provider: 'fastmail',
        address: 'kim@example.net',
        password: SECRET,
        services: { mail: { on: true, access: 'read' }, calendar: { on: true, access: 'write' }, contacts: { on: false } },
      },
    });
    expect(sent!.headers.get('Idempotency-Key')).toBeTruthy();
    await screen.findByTestId('account-acc_5a6b7c8d');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(toastText()).toContain('Compte ajouté');
    // Nothing of the secret is left on screen or in the browser's storage.
    expect(document.body.innerHTML).not.toContain(SECRET);
    for (let i = 0; i < window.localStorage.length; i += 1) {
      expect(window.localStorage.getItem(window.localStorage.key(i)!) ?? '').not.toContain(SECRET);
    }
    for (let i = 0; i < window.sessionStorage.length; i += 1) {
      expect(window.sessionStorage.getItem(window.sessionStorage.key(i)!) ?? '').not.toContain(SECRET);
    }
  });

  it('says under the password when the server refused it, and clears it', async () => {
    open({
      'POST /hub/v1/accounts': {
        status: 422,
        body: { detail: 'The server refused the login.', code: 'sign_in_failed', field: 'password' },
      },
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Ajouter un compte' }));
    await userEvent.click(screen.getByRole('button', { name: /^Autre/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Continuer' }));
    await userEvent.type(screen.getByLabelText('Adresse e-mail'), 'jo@example.org');
    await userEvent.type(screen.getByLabelText('Mot de passe d’application'), SECRET);
    await userEvent.click(screen.getByRole('button', { name: 'Connecter' }));
    // « Autre » asks for its servers first.
    expect(await screen.findByText('Indique le serveur IMAP.')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Serveur IMAP'), 'mail.example.org');
    await userEvent.type(screen.getByLabelText('Adresse CalDAV'), 'https://dav.example.org/cal/');
    await userEvent.type(screen.getByLabelText('Adresse CardDAV'), 'https://dav.example.org/card/');
    await userEvent.click(screen.getByRole('button', { name: 'Connecter' }));

    expect(await screen.findByText(/Le serveur a refusé la connexion : vérifie/)).toBeInTheDocument();
    expect(screen.getByLabelText('Mot de passe d’application')).toHaveValue('');
    expect(document.body.innerHTML).not.toContain(SECRET);
  });

  it('signs in with Microsoft: shows the code and reads the sign-in until it is done', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'], shouldAdvanceTime: true });
    vi.setSystemTime(NOW);
    let reads = 0;
    const { calls } = open({
      'POST /hub/v1/accounts/oauth/microsoft': { status: 201, body: fixtures.accountsFlowMicrosoft },
      'GET /hub/v1/accounts/flows/f_5e2c90ab14f7': () => {
        reads += 1;
        return { body: reads < 2 ? fixtures.accountsFlowMicrosoft : fixtures.accountsFlowDone };
      },
    });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(await screen.findByRole('button', { name: 'Ajouter un compte' }));
    await user.click(screen.getByRole('button', { name: /^Outlook/ }));
    await user.click(screen.getByRole('checkbox', { name: 'Mails' }));
    await user.click(screen.getByRole('button', { name: 'Se connecter avec Microsoft' }));

    expect((await screen.findByTestId('user-code')).textContent).toBe('ABCD-EFGH');
    expect(screen.getByRole('link', { name: 'Ouvrir la page de Microsoft' })).toHaveAttribute('href', 'https://microsoft.com/devicelogin');
    expect(writes(calls)[0]!.body).toEqual({ services: { mail: { on: false, access: 'read' }, calendar: { on: true, access: 'read' } } });
    expect(reads).toBe(0);

    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(reads).toBe(1);
    expect(screen.getByText('En attente de ta connexion…')).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(reads).toBe(2);

    await screen.findByTestId('account-acc_1d4f8a20');
    expect(screen.queryByTestId('user-code')).toBeNull();
    expect(toastText()).toContain('Compte ajouté');
    await act(() => vi.advanceTimersByTimeAsync(20000));
    expect(reads).toBe(2);
  });

  it('gives a Microsoft sign-in up on Cancel', async () => {
    const { calls } = open({
      'POST /hub/v1/accounts/oauth/microsoft': { status: 201, body: fixtures.accountsFlowMicrosoft },
      'DELETE /hub/v1/accounts/flows/f_5e2c90ab14f7': { status: 204 },
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Ajouter un compte' }));
    await userEvent.click(screen.getByRole('button', { name: /^Outlook/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Se connecter avec Microsoft' }));
    await screen.findByTestId('user-code');
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(writes(calls).map((call) => call.method)).toEqual(['POST', 'DELETE']));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('leaves for Google’s page, then reads the sign-in on the way back', async () => {
    const go = vi.spyOn(browser, 'go').mockImplementation(() => undefined);
    const { calls } = open({ 'POST /hub/v1/accounts/oauth/google/web': { status: 201, body: fixtures.accountsFlowGoogle } });
    await userEvent.click(await screen.findByRole('button', { name: 'Ajouter un compte' }));
    await userEvent.click(screen.getByRole('button', { name: /^Google/ }));
    expect(screen.getByRole('radio', { name: 'Se connecter avec Google' })).toBeChecked();
    await userEvent.click(screen.getByRole('button', { name: 'Se connecter avec Google' }));
    await waitFor(() => expect(go).toHaveBeenCalledWith(fixtures.accountsFlowGoogle.flow.authorize_url));
    // The sign-in asks for the calendar only: Gmail's mail takes an app password.
    expect(screen.queryByRole('checkbox', { name: 'Mails' })).toBeNull();
    expect(writes(calls)[0]!.body).toEqual({ services: { calendar: { on: true, access: 'read' } } });
  });

  it('finishes a Google sign-in when the hub sends the browser back with ?flow=', async () => {
    const done = clone(fixtures.accountsFlowDone);
    done.flow.id = 'f_9a1b2c3d4e5f';
    done.flow.provider = 'google';
    const { router } = open({ 'GET /hub/v1/accounts/flows/f_9a1b2c3d4e5f': { body: done } }, '/settings/accounts?flow=f_9a1b2c3d4e5f');
    await screen.findByTestId('account-acc_1d4f8a20');
    expect(toastText()).toContain('Compte ajouté');
    await waitFor(() => expect(router.state.location.search).toBe(''));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('says when the sign-in expired', async () => {
    const expired = clone(fixtures.accountsFlowMicrosoft);
    expired.flow.status = 'expired';
    open({ 'GET /hub/v1/accounts/flows/f_5e2c90ab14f7': { body: expired } }, '/settings/accounts?flow=f_5e2c90ab14f7');
    expect(await screen.findByText('Le code a expiré. Recommence la connexion.')).toBeInTheDocument();
  });

  it('is hidden on a hub that does not serve it', async () => {
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr', 'en'], features: ['tasks'] });
    const { calls } = open();
    expect(await screen.findByText('Cette fonctionnalité est coupée sur ton hub')).toBeInTheDocument();
    expect(calls.some((call) => call.path.startsWith('/hub/v1/accounts'))).toBe(false);
  });

  it('shows no Comptes link in Réglages on a hub without it', async () => {
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr', 'en'], features: ['tasks'] });
    open({}, '/settings');
    await screen.findByRole('heading', { level: 1, name: 'Réglages' });
    expect(screen.queryByRole('link', { name: /Comptes/ })).toBeNull();
  });

  it('shows the Comptes link in Réglages on a hub with it', async () => {
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr', 'en'], features: ['accounts'] });
    open({}, '/settings');
    expect(await screen.findByRole('link', { name: /Comptes/ })).toHaveAttribute('href', '/lineup/settings/accounts');
  });
});

describe('Reading the hub’s answers leniently', () => {
  it('skips what it cannot read and falls back on unknown values', () => {
    const read = readAccounts({
      providers: [{ id: 'new', auth: ['oauth', 'passkey'], services: ['mail', 'fax'], help_url: 'http://insecure.example' }, { name: 'no id' }, 7],
      accounts: [
        { id: 'acc_1', status: 'sleeping', services: { mail: { on: true, access: 'admin' }, calendar: 'odd', drive: {} } },
        { label: 'no id' },
        null,
      ],
      extra: true,
    });
    expect(read.providers).toHaveLength(1);
    expect(read.providers[0]).toMatchObject({ id: 'new', name: 'new', auth: ['oauth'], services: ['mail'], help_url: null });
    expect(read.accounts).toHaveLength(1);
    expect(read.accounts[0]).toMatchObject({ status: 'ok', services: { mail: { on: true, access: 'read' }, calendar: null, contacts: null } });
    expect(readAccounts('nonsense')).toEqual({ providers: [], accounts: [] });
  });

  it('never follows a sign-in address that is not https', () => {
    const flow = readFlow({ id: 'f_1', status: 'later', authorize_url: 'javascript:alert(1)', verification_uri: 'https://microsoft.com/devicelogin', interval: 0 });
    expect(flow).toMatchObject({ status: 'waiting', authorize_url: null, verification_uri: 'https://microsoft.com/devicelogin', interval: 5 });
  });
});
