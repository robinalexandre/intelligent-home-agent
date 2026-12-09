import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { FeatureState } from '../../api/features';
import type { Overview } from '../../api/overview';
import { aboutStore } from '../../shared/assistant';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn } from '../../test/renderApp';
import { offeredOverview } from '../today/todayModel';

afterEach(() => {
  vi.unstubAllGlobals();
});

const ALL = ['devices', 'settings', 'reminders', 'handoffs', 'tasks', 'guides', 'kb', 'knowledge', 'followups'];

function state(name: string, label: string, extra: Partial<FeatureState> = {}): FeatureState {
  return {
    name,
    label,
    setting: name.toUpperCase(),
    on: true,
    default: true,
    served: true,
    switchable: true,
    missing: null,
    restart_needed: false,
    ...extra,
  };
}

/** A hub whose meals are off until the app turns them on, and back. */
function hubWithSwitches(initiallyOn: boolean) {
  let mealsOn = initiallyOn;
  const features = () => [
    state('push', 'Notifications', { on: false, served: false, switchable: false, missing: 'Il faut HUB_PUSH et ses clés.' }),
    state('reminders', 'Rappels'),
    state('meals', 'Repas', { on: mealsOn, served: mealsOn }),
    state('guides', 'Séances et recettes'),
    state('kb', 'Base de connaissances'),
  ];
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/about': () => ({
      body: { assistant_name: 'Sam', languages: ['fr'], features: mealsOn ? [...ALL, 'meals'] : ALL },
    }),
    'GET /hub/v1/features': () => ({ body: { features: features() } }),
    'PUT /hub/v1/features/meals': (init) => {
      mealsOn = (JSON.parse(String(init.body)) as { on: boolean }).on;
      return { body: { feature: features().find((f) => f.name === 'meals') } };
    },
  });
  return calls;
}

const sidebar = () => screen.getByRole('complementary', { name: 'Barre latérale' });
const searchStatus = () => document.querySelector('.feature-search__status') as HTMLElement;

describe('optional features', () => {
  it('lists them in Réglages › Fonctionnalités and turns one off for the whole app', async () => {
    signIn();
    const calls = hubWithSwitches(true);
    renderApp('/settings/features');
    const meals = await screen.findByRole('switch', { name: 'Repas' });
    expect(meals).toBeChecked();
    await waitFor(() => expect(within(sidebar()).getByRole('link', { name: /Journal alimentaire/ })).toBeInTheDocument());
    // What the app cannot switch says what to set up on the server.
    expect(screen.getByText('Il faut HUB_PUSH et ses clés.')).toBeInTheDocument();
    expect(screen.queryByRole('switch', { name: 'Notifications' })).toBeNull();

    await userEvent.click(meals);
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT' && c.path === '/hub/v1/features/meals?lang=fr')).toBe(true));
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ on: false });
    // /about is read again at once: meals leave the sidebar.
    await waitFor(() => expect(within(sidebar()).queryByRole('link', { name: /Journal alimentaire/ })).toBeNull());
    expect(await screen.findByRole('switch', { name: 'Repas' })).not.toBeChecked();
  });

  it('shows a link to the features in Réglages', async () => {
    signIn();
    hubWithSwitches(true);
    renderApp('/settings');
    expect(await screen.findByRole('link', { name: /Fonctionnalités/ })).toHaveAttribute('href', '/lineup/settings/features');
  });

  it('opens a deep link of a feature turned off on a page that turns it back on', async () => {
    signIn();
    // What the last /about said, kept on this device.
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr'], features: ALL });
    const calls = hubWithSwitches(false);
    renderApp('/meals');
    expect(await screen.findByRole('heading', { name: /«\sRepas\s» est coupée sur ton hub/ })).toBeInTheDocument();
    // Its screen never asks the hub for meals.
    expect(calls.some((c) => c.path.startsWith('/hub/v1/meals'))).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'Rallumer' }));
    await waitFor(() => expect(screen.queryByRole('heading', { name: /est coupée sur ton hub/ })).toBeNull());
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ on: true });
    await waitFor(() => expect(within(sidebar()).getByRole('link', { name: /Journal alimentaire/ })).toBeInTheDocument());
  });

  it('hides the settings screen of a feature the hub does not serve', async () => {
    signIn();
    hubWithSwitches(true);
    renderApp('/settings/sentinel');
    expect(await screen.findByRole('heading', { name: /coupée sur ton hub/ })).toBeInTheDocument();
    // Not switchable from here: no button, a way to the list.
    expect(screen.queryByRole('button', { name: 'Rallumer' })).toBeNull();
    expect(screen.getByRole('link', { name: 'Voir les fonctionnalités' })).toBeInTheDocument();
  });

  it('says what waits for the server to restart', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: ALL } },
      'GET /hub/v1/features': {
        body: {
          features: [
            state('meals', 'Repas', { on: false, served: false, restart_needed: true }),
            state('guides', 'Séances et recettes', { restart_needed: true }),
            state('autonomy', 'Accords permanents', { served: false, restart_needed: true }),
          ],
        },
      },
    });
    renderApp('/settings/features');
    expect(await screen.findByText(/Masquée\s; Sam s’en sert jusqu’au prochain démarrage/)).toBeInTheDocument();
    expect(screen.getByText(/Allumée ici\s; Sam s’en servira/)).toBeInTheDocument();
    expect(screen.getByText(/elle apparaîtra au prochain démarrage du serveur/)).toBeInTheDocument();
  });

  it('links WhatsApp with its QR code once the server runs it', async () => {
    signIn();
    let linking = 'scan';
    mockFetch({
      'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: ALL } },
      'GET /hub/v1/features': { body: { features: [state('whatsapp', 'WhatsApp')] } },
      'GET /hub/v1/whatsapp/link': () => ({
        body: { state: linking, qr: linking === 'scan' ? 'data:image/png;base64,iVBORw0KGgo=' : null, chat: false },
      }),
    });
    renderApp('/settings/features');
    const qr = await screen.findByRole('img', { name: 'Code QR qui lie WhatsApp' });
    expect(qr).toHaveAttribute('src', 'data:image/png;base64,iVBORw0KGgo=');
    expect(screen.getByText(/Appareils connectés › Connecter un appareil/)).toBeInTheDocument();
    linking = 'linked';
    expect(await screen.findByText(/WhatsApp est lié/, {}, { timeout: 8000 })).toBeInTheDocument();
  }, 10000);

  it('opens the remote browser through a one-time link', async () => {
    signIn();
    const opened = { opener: {} as unknown, location: { href: '' }, close: vi.fn() };
    vi.stubGlobal('open', vi.fn(() => opened));
    const calls = mockFetch({
      'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: ALL } },
      'GET /hub/v1/features': {
        body: { features: [state('browser', 'Navigateur à distance'), state('whatsapp', 'WhatsApp', { on: false, served: false })] },
      },
      'POST /hub/v1/browser/door': { body: { link: 'https://203.0.113.5:8443/browser-door/open?code=abc', expires_in: 600 } },
    });
    renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: 'Ouvrir le navigateur' }));
    await waitFor(() => expect(opened.location.href).toBe('https://203.0.113.5:8443/browser-door/open?code=abc'));
    expect(opened.opener).toBeNull();
    expect(calls.some((c) => c.method === 'POST' && c.path === '/hub/v1/browser/door')).toBe(true);
    // WhatsApp off: no code asked for.
    expect(calls.some((c) => c.path.startsWith('/hub/v1/whatsapp'))).toBe(false);
  });

  it('groups the features like the setup, each with its own line and one clear state', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: ALL } },
      'GET /hub/v1/features': { body: fixtures.features },
      'GET /hub/v1/to-connect': { body: fixtures.toConnect },
    });
    renderApp('/settings/features');
    // What was chosen at setup and still waits for an account comes first.
    const todo = await screen.findByRole('region', { name: '3 choses à connecter' });
    expect(within(todo).getByText('Mails, nouveaux mails et relances')).toBeInTheDocument();
    expect(within(todo).getByRole('link', { name: 'Guide : Vos espaces de stockage' })).toHaveAttribute(
      'href',
      'https://lineup-agent.tech/docs/drives/',
    );
    // Then the setup's groups, in its order, folded, each with its count and how many are on.
    const groups = [...document.querySelectorAll('.feature-group__label')].map((label) => label.textContent);
    expect(groups).toEqual([
      'Ce qu\'il apprend de vous',
      'Où lui parler',
      'Mails et agenda',
      'Maison et voiture',
      'Santé, sport, dehors',
      'Lieux',
      'Travail et code',
      'Argent',
      'Le web',
    ]);
    expect(screen.queryByRole('switch')).toBeNull();
    expect(screen.getByRole('button', { name: /Travail et code\s*7 fonctions, 3 activées/ })).toHaveAttribute('aria-expanded', 'false');
    await userEvent.click(screen.getByRole('button', { name: /Travail et code/ }));
    await userEvent.click(screen.getByRole('button', { name: /Où lui parler/ }));
    const work = screen.getByRole('region', { name: 'Travail et code' });
    expect(within(work).getByRole('switch', { name: 'Rappels' })).toBeChecked();
    expect(within(work).getByRole('switch', { name: 'Sessions de code' })).not.toBeChecked();
    expect(within(work).getByText('Tes rappels, ajoutés, reportés et terminés depuis l\'app.')).toBeInTheDocument();
    // Coding jobs need a runner the app cannot add: to connect, why not here, and its guide.
    const jobs = work.querySelector('[data-testid="feature-jobs"]') as HTMLElement;
    expect(within(jobs).getByText('À connecter')).toBeInTheDocument();
    expect(within(jobs).getByText(/scripts\/jobs_setup\.py/)).toBeInTheDocument();
    expect(within(jobs).queryByRole('button', { name: /Configurer/ })).toBeNull();
    expect(within(jobs).getByRole('link', { name: 'Guide : Tâches de code' })).toHaveAttribute('href', 'https://lineup-agent.tech/docs/jobs/');
    // Notifications are set on each phone, said once.
    const talk = screen.getByRole('region', { name: 'Où lui parler' });
    expect(within(talk).getByText('Sur chaque téléphone')).toBeInTheDocument();
    expect(screen.getAllByText(/Réglages › Notifications/)).toHaveLength(1);
    // Every row says what it does in its own words.
    const lines = fixtures.features.features.map((feature) => feature.description);
    expect(new Set(lines).size).toBe(lines.length);
    expect(screen.queryByText(/À mettre en place sur le serveur/)).toBeNull();
  });

  it('remembers on this device which groups were opened', async () => {
    signIn();
    const routes = {
      'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: ALL } },
      'GET /hub/v1/features': { body: fixtures.features },
    };
    mockFetch(routes);
    const first = renderApp('/settings/features');
    await userEvent.click(await screen.findByRole('button', { name: /Argent/ }));
    expect(screen.getByRole('button', { name: /Argent/ })).toHaveAttribute('aria-expanded', 'true');
    expect(JSON.parse(window.localStorage.getItem('lineup.features.open-groups.v1') ?? '[]')).toEqual(['money']);
    first.unmount();
    mockFetch(routes);
    renderApp('/settings/features');
    const money = await screen.findByRole('region', { name: 'Argent' });
    expect(within(money).getByText('Connecteurs (MCP) : ta banque, tes outils')).toBeVisible();
    expect(screen.getByRole('button', { name: /Le web/ })).toHaveAttribute('aria-expanded', 'false');
    // Closed again, it stays closed.
    await userEvent.click(screen.getByRole('button', { name: /Argent/ }));
    expect(JSON.parse(window.localStorage.getItem('lineup.features.open-groups.v1') ?? '[]')).toEqual([]);
  });

  it('finds a feature by its name, its line or its group, accents or not, and opens its group', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: ALL } },
      'GET /hub/v1/features': { body: fixtures.features },
      'GET /hub/v1/to-connect': { body: fixtures.toConnect },
    });
    renderApp('/settings/features');
    const search = await screen.findByRole('searchbox', { name: 'Chercher une fonctionnalité' });
    // A name, typed without its accent.
    await userEvent.type(search, 'reves');
    expect(searchStatus()).toHaveTextContent('1 résultat');
    const learns = screen.getByRole('region', { name: 'Ce qu\'il apprend de vous' });
    expect(within(learns).getByText('Rêves de la nuit')).toBeVisible();
    expect(within(learns).queryByText('Accords permanents')).toBeNull();
    expect(screen.queryByRole('region', { name: 'Travail et code' })).toBeNull();
    // A word of a line.
    await userEvent.clear(search);
    await userEvent.type(search, 'QONTO');
    expect(searchStatus()).toHaveTextContent('1 résultat');
    expect(within(screen.getByRole('region', { name: 'Argent' })).getByText(/Connecteurs \(MCP\)/)).toBeVisible();
    // A group: all of it.
    await userEvent.clear(search);
    await userEvent.type(search, 'argent');
    expect(searchStatus()).toHaveTextContent('2 résultats');
    // Several words must all be there.
    await userEvent.clear(search);
    await userEvent.type(search, 'maison zone');
    expect(searchStatus()).toHaveTextContent('1 résultat');
    expect(screen.getByText('Vérifier la maison quand tu quittes la zone de la maison')).toBeVisible();
    // Nothing found says so; Escape clears the search and folds the groups again.
    await userEvent.clear(search);
    await userEvent.type(search, 'zzz');
    expect(searchStatus()).toHaveTextContent('Aucune fonctionnalité ne correspond à « zzz ».');
    expect(screen.queryByRole('region', { name: 'Argent' })).toBeNull();
    await userEvent.type(search, '{Escape}');
    expect(search).toHaveValue('');
    expect(screen.getByRole('button', { name: /Argent/ })).toHaveAttribute('aria-expanded', 'false');
    // The search never changes what the device keeps open.
    expect(window.localStorage.getItem('lineup.features.open-groups.v1')).toBeNull();
  });

  it('never lists what works on a hub that lets the app switch nothing as to set up', async () => {
    signIn();
    // A hub that predates the groups and serves its features without letting the app switch
    // them: what it serves is on, what it does not is to connect, push is on each phone.
    const served = (name: string, label: string) =>
      state(name, label, { switchable: false, set_in: undefined, description: undefined, group: undefined, group_label: undefined });
    mockFetch({
      'GET /hub/v1/about': { body: { assistant_name: 'Sam', languages: ['fr'], features: ALL } },
      'GET /hub/v1/features': {
        body: {
          features: [
            served('push', 'Notifications'),
            served('reminders', 'Rappels'),
            served('chat', 'Discussion avec Sam'),
            served('requests', 'Demandes à Sam'),
            state('kb', 'Base de connaissances', { on: false, served: false, switchable: false, missing: 'Il faut KB_URL sur le serveur.' }),
          ],
        },
      },
    });
    renderApp('/settings/features');
    await screen.findByText('Discussion avec Sam');
    const reminders = document.querySelector('[data-testid="feature-reminders"]') as HTMLElement;
    expect(within(reminders).getByText('Activé')).toBeInTheDocument();
    expect(screen.getAllByText('Activé')).toHaveLength(3);
    expect(screen.getAllByText('Sur chaque téléphone')).toHaveLength(1);
    expect(screen.getAllByText(/Réglages › Notifications/)).toHaveLength(1);
    expect(screen.getByText('À connecter')).toBeInTheDocument();
    expect(screen.queryByRole('switch')).toBeNull();
    expect(screen.queryByText(/À mettre en place/)).toBeNull();
    // No group named by the hub: one list, no heading, and nothing to connect from an older hub.
    expect(screen.queryAllByRole('heading', { level: 2 })).toHaveLength(0);
  });

  it('keeps Aujourd’hui to the features that are on', () => {
    const overview = fixtures.overview as unknown as Overview;
    const withMeals: Overview = {
      ...overview,
      today: { ...overview.today, meals: { meals: 1, protein_g: 30, kcal: 500, targets: { protein_g: [100, 130], kcal: [1800, 2200] } } as never },
    };
    const kept = offeredOverview(withMeals, (feature) => feature !== 'meals' && feature !== 'reminders');
    expect(kept.today.meals).toBeNull();
    expect(kept.today.reminders_later).toEqual([]);
    expect([...kept.attention, ...kept.news, ...kept.running].some((item) => item.kind === 'reminder')).toBe(false);
    expect(offeredOverview(withMeals, () => true).today.meals).not.toBeNull();
  });
});
