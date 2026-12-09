import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppProviders, createQueryClient } from '../../app/App';
import { BASE_PATH } from '../../app/links';
import { savedRunStore } from '../../shared/persoState';
import { undoWindow } from '../../shared/staging';
import { clone, fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';
import { ProgrammeView } from './ProgrammeView';
import { RunnerEngine } from './runnerEngine';
import { timeline } from './model';

const NOW = new Date('2026-11-26T14:35:00Z'); // 15:35 in Paris, the fixtures' day
const NB = ' ';
const GUIDE = 'programme-haut-du-corps';
const LOG = 'b314700461e0';

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
  undoWindow.ms = 30;
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  undoWindow.ms = 5000;
});

function routes(extra: MockRoutes = {}): MockRoutes {
  return {
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/guides': { body: fixtures.guides },
    'GET /hub/v1/logs': { body: fixtures.logs },
    [`GET /hub/v1/guides/${GUIDE}`]: { body: fixtures.guideWorkout },
    [`GET /hub/v1/logs/${LOG}`]: { body: fixtures.log },
    'GET /hub/v1/exercises/history': { body: fixtures.exerciseHistory },
    [`POST /hub/v1/guides/${GUIDE}/logs`]: { status: 201, body: fixtures.logCreated },
    [`PUT /hub/v1/logs/${LOG}`]: { body: fixtures.logUpdated },
    [`DELETE /hub/v1/logs/${LOG}`]: { status: 204 },
    ...extra,
  };
}

function open(path: string, extra: MockRoutes = {}) {
  signIn();
  const calls = mockFetch(routes(extra));
  return { ...renderApp(path), calls };
}

const writes = (calls: ReturnType<typeof mockFetch>) => calls.filter((call) => call.method !== 'GET');
const toastText = () => document.querySelector('.toast-region')?.textContent ?? '';

describe('Sport', () => {
  it('lists the history row and the programmes with their latest session', async () => {
    open('/sport');
    const programme = await screen.findByRole('link', { name: /Programme haut du corps/ });
    expect(programme).toHaveTextContent('Séance A · Séance B');
    expect(programme).toHaveTextContent('Séance A · il y a 2 j');
    const history = screen.getByRole('link', { name: /Historique des séances/ });
    expect(history).toHaveTextContent('Séances faites, ressentis, semaine par semaine');
    expect(within(history).getByLabelText('1 séance cette semaine')).toBeInTheDocument();
    expect(programme.getAttribute('href')).toBe(`${BASE_PATH}/guide/${GUIDE}`);
  });

  it('says when there is no programme yet, and when it is offline with nothing in memory', async () => {
    open('/sport', { 'GET /hub/v1/guides': { body: fixtures.guidesEmpty } });
    await waitFor(() => expect(document.body.textContent).toContain(`Pas encore de programme : demande-en un à Sam.`));
  });

  it('says it is offline when nothing is in memory', async () => {
    signIn();
    mockFetch(routes());
    const fallback = vi.mocked(fetch).getMockImplementation()!;
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      if (String(input).includes('/guides')) throw new TypeError('Failed to fetch');
      return fallback(input, init);
    });
    renderApp('/sport');
    expect(await screen.findByText('Hors ligne, et rien en mémoire pour l’instant.')).toBeInTheDocument();
  });

  it('shows a week of the history by day, with the weeks before', async () => {
    const { calls } = open('/sport?week=2026-11-26');
    expect(await screen.findByRole('heading', { name: 'Cette semaine' })).toBeInTheDocument();
    const day = await screen.findByRole('region', { name: 'Mardi 24 novembre' });
    const card = within(day).getByRole('button', { name: /Programme haut du corps/ });
    expect(card.textContent).toContain(`mar. 24 · 18${NB}h${NB}35 · Séance A`);
    expect(card.textContent).toContain(`38${NB}min`);
    expect(card).toHaveTextContent('Bien');
    expect(card).toHaveTextContent('3/3 tours');
    expect(within(card).getAllByLabelText('Tour 2, effort 7').length).toBe(1);
    expect(calls.some((call) => call.path === '/hub/v1/logs?from=2026-11-23&to=2026-11-29')).toBe(true);
    const previous = screen.getByRole('region', { name: 'Semaines précédentes' });
    expect(within(previous).getByRole('button', { name: /Semaine dernière/ })).toHaveTextContent('3 séances');
    expect(screen.getByRole('button', { name: 'Semaine suivante' })).toBeDisabled();
  });

  it('lists the planned sessions and adds one in the phone’s zone', async () => {
    const schedule = { slots: [{ weekday: 2, time: '14:00' }], tz: 'Europe/Paris', window: null };
    const added = { ...schedule, slots: [...schedule.slots, { weekday: 5, time: '07:30' }] };
    const { calls } = open('/sport', {
      'GET /hub/v1/workouts/schedule': { body: schedule },
      'PUT /hub/v1/workouts/schedule': { body: added },
    });
    const section = await screen.findByRole('region', { name: 'Séances prévues' });
    expect(within(section).getByText('Mardi · 14:00')).toBeInTheDocument();
    expect(section).toHaveTextContent('Aujourd’hui te propose ta séance à partir de 2 h avant chaque créneau.');
    fireEvent.change(within(section).getByLabelText('Jour'), { target: { value: '5' } });
    fireEvent.change(within(section).getByLabelText('Heure'), { target: { value: '07:30' } });
    await userEvent.click(within(section).getByRole('button', { name: 'Ajouter un créneau' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    const put = writes(calls)[0]!;
    expect(`${put.method} ${put.path}`).toBe('PUT /hub/v1/workouts/schedule');
    expect(put.body).toEqual({
      slots: [
        { weekday: 2, time: '14:00' },
        { weekday: 5, time: '07:30' },
      ],
      tz: 'Europe/Paris',
    });
    expect(await within(section).findByText('Vendredi · 07:30')).toBeInTheDocument();
  });

  it('removes a planned session, and says the session no longer shows on Aujourd’hui', async () => {
    const schedule = { slots: [{ weekday: 2, time: '14:00' }], tz: 'Europe/Paris', window: null };
    const { calls } = open('/sport', {
      'GET /hub/v1/workouts/schedule': { body: schedule },
      'PUT /hub/v1/workouts/schedule': { body: { ...schedule, slots: [] } },
    });
    const section = await screen.findByRole('region', { name: 'Séances prévues' });
    await userEvent.click(within(section).getByRole('button', { name: 'Retirer le créneau Mardi · 14:00' }));
    await waitFor(() => expect(writes(calls).map((call) => call.body)).toEqual([{ slots: [], tz: 'Europe/Paris' }]));
    expect(await within(section).findByText('Aucun créneau : la séance ne s’affiche pas sur Aujourd’hui.')).toBeInTheDocument();
  });

  it('hides the planned sessions on a server that does not know them', async () => {
    open('/sport', { 'GET /hub/v1/workouts/schedule': { status: 404, body: { detail: 'Not found', code: 'not_found' } } });
    await screen.findByRole('link', { name: /Programme haut du corps/ });
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByRole('region', { name: 'Séances prévues' })).toBeNull();
  });

  it('shows a day with no session', async () => {
    open('/sport?day=2026-11-25');
    expect(await screen.findByText('Pas de séance ce jour-là.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Hier' })).toBeInTheDocument();
  });

  it('adds a session done afterwards, the next one of the programme, every round done', async () => {
    const { calls } = open('/sport');
    await screen.findByRole('link', { name: /Programme haut du corps/ });
    await userEvent.click(screen.getByRole('button', { name: 'Séance faite' }));
    const dialog = await screen.findByRole('dialog', { name: 'Séance faite' });
    expect(await within(dialog).findByRole('radio', { name: 'Séance B' })).toHaveAttribute('aria-checked', 'true');
    expect(within(dialog).getByText('Ajoutée après coup')).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('radio', { name: 'Bien' }));
    await userEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    const post = writes(calls)[0]!;
    expect(post.method).toBe('POST');
    expect(post.path).toBe(`/hub/v1/guides/${GUIDE}/logs`);
    expect(post.headers.get('Idempotency-Key')).toBeTruthy();
    const body = post.body as Record<string, unknown>;
    expect(body).toMatchObject({
      source: 'later',
      session: 'Séance B',
      started_at: '2026-11-26T14:35:00Z',
      completed: true,
      feeling: 4,
      notes: '',
      local_day: '2026-11-26',
      local_time: '15:35',
      tz: 'Europe/Paris',
    });
    // The session's estimate, in whole minutes.
    expect((body.duration_seconds as number) % 60).toBe(0);
    expect(body.finished_at).toBe(new Date(NOW.getTime() + (body.duration_seconds as number) * 1000).toISOString().replace('.000', ''));
    expect((body.circuits as { rounds_done: number; rounds_planned: number; exercises: { reps: string }[] }[])[0]).toMatchObject({
      name: 'Force',
      rounds_done: 4,
      rounds_planned: 4,
    });
    await waitFor(() => expect(toastText()).toContain('Séance ajoutée'));
  });

  it('edits a logged session (PUT, the whole log)', async () => {
    const { calls } = open('/sport?week=2026-11-26');
    const day = await screen.findByRole('region', { name: 'Mardi 24 novembre' });
    await userEvent.click(within(day).getByRole('button', { name: /Programme haut du corps/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Modifier la séance' });
    expect(within(dialog).getByText('Séance chronométrée')).toBeInTheDocument();
    const notes = within(dialog).getByRole('textbox', { name: 'Notes' });
    await userEvent.clear(notes);
    await userEvent.type(notes, 'Genoux un peu raides.');
    // Two rounds instead of three: the third round's efforts go.
    await userEvent.click(within(dialog).getAllByRole('button', { name: 'Tour 3, fait' })[0]!);
    await userEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    const put = writes(calls)[0]!;
    expect(put.method).toBe('PUT');
    expect(put.path).toBe(`/hub/v1/logs/${LOG}`);
    const body = put.body as { source: string; notes: string; completed: boolean; local_day: string; local_time: string; circuits: { rounds_done: number; exercises: { efforts: { round: number }[] }[] }[] };
    expect(body).toMatchObject({ source: 'timer', notes: 'Genoux un peu raides.', completed: false, local_day: '2026-11-24', local_time: '18:35' });
    expect(body.circuits[1]!.rounds_done).toBe(2);
    expect(body.circuits[1]!.exercises[0]!.efforts.map((e) => e.round)).toEqual([1, 2]);
    await waitFor(() => expect(toastText()).toContain('Séance mise à jour'));
  });

  it('deletes a session behind the undo toast, then sends the DELETE', async () => {
    const { calls } = open('/sport?week=2026-11-26');
    const day = await screen.findByRole('region', { name: 'Mardi 24 novembre' });
    await userEvent.click(within(day).getByRole('button', { name: /Programme haut du corps/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Modifier la séance' });
    // The undo window runs on the test's clock: on a slow runner a real one could lapse before the
    // checks below, send the DELETE and bring the session back with the refetch.
    vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'], now: NOW });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Supprimer la séance' }));
    expect(toastText()).toContain('Séance supprimée');
    expect(screen.queryByRole('region', { name: 'Mardi 24 novembre' })).toBeNull();
    expect(writes(calls)).toEqual([]);
    await act(() => vi.advanceTimersByTimeAsync(undoWindow.ms));
    vi.useRealTimers();
    await waitFor(() => expect(writes(calls).map((call) => `${call.method} ${call.path}`)).toEqual([`DELETE /hub/v1/logs/${LOG}`]));
  });

  it('takes a delete back with Annuler', async () => {
    const { calls } = open('/sport?week=2026-11-26');
    undoWindow.ms = 5000;
    const day = await screen.findByRole('region', { name: 'Mardi 24 novembre' });
    await userEvent.click(within(day).getByRole('button', { name: /Programme haut du corps/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Supprimer la séance' }));
    await userEvent.click(within(document.querySelector('.toast-region') as HTMLElement).getByRole('button', { name: 'Annuler' }));
    expect(await screen.findByRole('region', { name: 'Mardi 24 novembre' })).toBeInTheDocument();
    expect(writes(calls)).toEqual([]);
  });

  it('opens hub://log/<id> as that log’s form over its day', async () => {
    open(`/log/${LOG}`);
    const dialog = await screen.findByRole('dialog', { name: 'Modifier la séance' });
    expect(await within(dialog).findByLabelText('Date')).toHaveValue('2026-11-24');
    expect(within(dialog).getByLabelText('Heure')).toHaveValue('18:35');
    expect(await screen.findByRole('heading', { name: 'Mardi 24 novembre' })).toBeInTheDocument();
  });
});

describe('the runner', () => {
  it('runs Séance B with the keyboard to the Bilan and logs it (source timer)', async () => {
    const { calls, router } = open(`/workout/${GUIDE}/1`);
    expect(await screen.findByRole('timer', { name: 'Prêt ?' })).toBeInTheDocument();
    expect(savedRunStore.get()).toMatchObject({ guideId: GUIDE, session: 1, sessionName: 'Séance B', index: 0 });
    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('timer', { name: 'Travail' })).toHaveTextContent('8répétitions');
    expect(screen.getByText('Tractions australiennes')).toBeInTheDocument();
    // Enter marks the reps step done; the effort bar shows through the rest.
    await userEvent.keyboard('{Enter}');
    expect(screen.getByRole('timer', { name: 'Repos' })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Ressenti · Tractions australiennes · Tour 1/4' })).toBeInTheDocument();
    await userEvent.keyboard('7');
    await waitFor(() => expect(toastText()).toContain('Ressenti noté'));
    const steps = timeline(fixtures.guideWorkout.guide.sessions[1]!).length;
    for (let i = 2; i < steps; i += 1) await userEvent.keyboard('{ArrowRight}');
    await userEvent.keyboard('{ArrowRight}');
    expect(await screen.findByRole('heading', { name: 'Bravo !' })).toBeInTheDocument();
    expect(screen.queryByText('À noter')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('radio', { name: 'Facile' }));
    await userEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    const post = writes(calls)[0]!;
    expect(post.path).toBe(`/hub/v1/guides/${GUIDE}/logs`);
    const body = post.body as { source: string; session: string; completed: boolean; feeling: number; started_at: string; local_day: string; circuits: { rounds_done: number; exercises: { name: string; reps: string; efforts: unknown[] }[] }[] };
    expect(body).toMatchObject({ source: 'timer', session: 'Séance B', completed: true, feeling: 5, started_at: '2026-11-26T14:35:00Z', local_day: '2026-11-26' });
    expect(body.circuits[0]!.rounds_done).toBe(4);
    expect(body.circuits[0]!.exercises[0]).toMatchObject({ name: 'Tractions australiennes', reps: '8', efforts: [{ round: 1, rpe: 7, note: '' }] });
    await waitFor(() => expect(router.state.location.pathname).toBe(`${BASE_PATH}/guide/${GUIDE}`));
    expect(savedRunStore.get()).toBeNull();
  });

  it('stops early with Fin, then keeps the run when the send fails', async () => {
    const { calls } = open(`/workout/${GUIDE}/0`, {
      [`POST /hub/v1/guides/${GUIDE}/logs`]: { status: 500, body: { detail: 'Boom', code: 'internal' } },
    });
    await screen.findByRole('timer', { name: 'Prêt ?' });
    await userEvent.click(screen.getByRole('button', { name: 'Fin' }));
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Terminer' }));
    expect(await screen.findByRole('heading', { name: 'Bilan' })).toBeInTheDocument();
    expect(screen.getByText('Séance arrêtée')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect((writes(calls)[0]!.body as { completed: boolean }).completed).toBe(false);
    await waitFor(() => expect(toastText()).toContain('Échec de l’envoi'));
    expect(savedRunStore.get()).not.toBeNull();
  });

  it('takes a saved run up again, paused on its step', async () => {
    const steps = timeline(fixtures.guideWorkout.guide.sessions[0]!);
    const t0 = NOW.getTime() - 60_000;
    const { engine } = RunnerEngine.start(steps, 0, t0);
    engine.jump(1, t0 + 10_000);
    savedRunStore.set({
      guideId: GUIDE,
      session: 0,
      sessionName: 'Séance A',
      guideTitle: 'Programme haut du corps',
      index: 1,
      total: steps.length,
      startedAt: t0,
      updated: t0 + 10_000,
      state: engine.state,
    });
    open(`/workout/${GUIDE}/0`);
    const ring = await screen.findByRole('timer', { name: 'Travail' });
    expect(ring).toHaveTextContent('0:45');
    expect(ring).toHaveTextContent('En pause');
    expect(screen.getByText('Rotations des épaules')).toBeInTheDocument();
  });
});

describe('Programme', () => {
  function renderProgramme() {
    signIn();
    const calls = mockFetch(routes());
    const guide = clone(fixtures.guideWorkout);
    const router = createMemoryRouter(
      [
        { path: '/guide/:id', element: <ProgrammeView guide={guide.guide} logs={guide.logs} /> },
        { path: '/workout/:guideId/:session', element: <p>runner</p> },
        { path: '/sport', element: <p>sport</p> },
      ],
      { basename: BASE_PATH, initialEntries: [`${BASE_PATH}/guide/${GUIDE}`] },
    );
    const queryClient = createQueryClient();
    queryClient.setDefaultOptions({ queries: { retry: false } });
    render(
      <AppProviders queryClient={queryClient}>
        <RouterProvider router={router} />
      </AppProviders>,
    );
    return { router, calls };
  }

  it('shows each session with its circuits and numbered exercises', async () => {
    renderProgramme();
    expect(screen.getByRole('heading', { level: 1, name: 'Programme haut du corps' })).toBeInTheDocument();
    const card = screen.getByRole('article', { name: 'Séance A' });
    expect(card).toHaveTextContent('6 exercices');
    expect(card).toHaveTextContent('× 3 tours');
    expect(card.textContent).toContain(`repos 20${NB}s entre exercices · 1${NB}min${NB}30 entre tours`);
    expect(within(card).getByRole('button', { name: /Pompes/ })).toHaveTextContent('12 répétitions');
    expect(screen.getByRole('region', { name: 'Dernières séances' })).toHaveTextContent('Séance A');
  });

  it('opens an exercise sheet with its last times', async () => {
    renderProgramme();
    await userEvent.click(within(screen.getByRole('article', { name: 'Séance A' })).getByRole('button', { name: /Pompes/ }));
    const sheet = await screen.findByRole('dialog', { name: 'Pompes' });
    expect(sheet.textContent).toContain(`Dans cette séance : Circuit principal · 3 tours`);
    expect(await within(sheet).findByText('mar. 24 nov.')).toBeInTheDocument();
  });

  it('asks before replacing a run in progress, and resumes it', async () => {
    savedRunStore.set({
      guideId: GUIDE,
      session: 0,
      sessionName: 'Séance A',
      guideTitle: 'Programme haut du corps',
      index: 3,
      total: 28,
      startedAt: NOW.getTime() - 600_000,
      updated: NOW.getTime() - 60_000,
      state: {},
    });
    const { router } = renderProgramme();
    expect(screen.getByRole('button', { name: /Reprendre · Séance A/ })).toHaveTextContent('étape 4 sur 28');
    await userEvent.click(screen.getByRole('button', { name: 'Commencer la séance, Séance B' }));
    const dialog = screen.getByRole('alertdialog', { name: 'Une séance est en cours. La reprendre ou recommencer ?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reprendre' }));
    expect(router.state.location.pathname).toBe(`${BASE_PATH}/workout/${GUIDE}/0`);
  });
});
