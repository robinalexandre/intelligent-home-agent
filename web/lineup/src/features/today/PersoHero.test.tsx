import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { aboutStore } from '../../shared/assistant';
import { cookingStore, savedRunStore, type SavedRun } from '../../shared/persoState';
import { timers, timersStore, type KitchenTimer } from '../../shared/timers';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';
import type { WorkoutSchedule } from '../../api/guides';
import { estimatedSeconds, mealWindow, nextSessionIndex, sessionOffered } from './heroModel';

const AFTERNOON = new Date('2026-11-26T14:35:00Z'); // 15:35 in Paris: between meals
const LUNCH = new Date('2026-11-26T11:00:00Z'); // 12:00 in Paris
const NBSP = ' ';
const NNBSP = ' ';

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function at(date: Date) {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(date);
}

beforeEach(() => at(AFTERNOON));

function open(routes: MockRoutes = {}, scope: 'perso' | 'all' | 'pro' = 'perso') {
  window.localStorage.setItem('lineup.scope', scope);
  signIn();
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/guides': { body: fixtures.guides },
    'GET /hub/v1/guides/programme-haut-du-corps': { body: fixtures.guideWorkout },
    'GET /hub/v1/meals': { body: fixtures.meals },
    ...routes,
  });
  return { ...renderApp('/today'), calls };
}

const hero = () => screen.findByRole('region', { name: 'À la une en Perso' });

/** The overview of a server that knows the planned sessions. */
function withSchedule(schedule: WorkoutSchedule) {
  return { ...fixtures.overview, today: { ...fixtures.overview.today, workout_schedule: schedule } };
}

function timer(partial: Partial<KitchenTimer> & { key: string; label: string }): KitchenTimer {
  const now = Date.now();
  return { guide: null, guideId: null, total: 600, end: now + 240_000, remaining: null, done: false, created: now, ...partial };
}

function run(partial: Partial<SavedRun> = {}): SavedRun {
  const now = Date.now();
  return {
    guideId: 'programme-haut-du-corps',
    session: 0,
    sessionName: 'Séance A',
    guideTitle: 'Programme haut du corps',
    index: 13,
    total: 42,
    startedAt: now - 20 * 60_000,
    updated: now - 60 * 60_000,
    state: {},
    ...partial,
  };
}

describe('the hero rules', () => {
  it('knows the meal windows', () => {
    expect(mealWindow(new Date(2026, 10, 26, 7, 0))).toBe('breakfast');
    expect(mealWindow(new Date(2026, 10, 26, 10, 30))).toBe('lunch');
    expect(mealWindow(new Date(2026, 10, 26, 15, 35))).toBeNull();
    expect(mealWindow(new Date(2026, 10, 26, 22, 29))).toBe('dinner');
    expect(mealWindow(new Date(2026, 10, 26, 22, 30))).toBeNull();
  });

  it('takes the session after the last one, back to the first', () => {
    expect(nextSessionIndex('Séance A', ['Séance A', 'Séance B'])).toBe(1);
    expect(nextSessionIndex('Séance B', ['Séance A', 'Séance B'])).toBe(0);
    expect(nextSessionIndex('Gone', ['Séance A', 'Séance B'])).toBe(0);
    expect(nextSessionIndex(null, ['Séance A'])).toBe(0);
    expect(nextSessionIndex('x', [])).toBeNull();
  });

  it('offers the next session always from an older server, else only in a planned window', () => {
    const now = new Date('2026-11-26T14:35:00Z');
    const window = { day: '2026-11-26', weekday: 4, time: '16:00', from: '2026-11-26T14:00:00Z', until: '2026-11-26T23:00:00Z' };
    const schedule = { slots: [{ weekday: 4, time: '16:00' }], tz: 'Europe/Paris', window };
    expect(sessionOffered(undefined, now)).toBe(true);
    expect(sessionOffered(null, now)).toBe(false);
    expect(sessionOffered({ slots: [], tz: 'Europe/Paris', window: null }, now)).toBe(false);
    expect(sessionOffered(schedule, now)).toBe(true);
    expect(sessionOffered(schedule, new Date('2026-11-26T13:59:59Z'))).toBe(false);
    expect(sessionOffered(schedule, new Date('2026-11-26T23:00:00Z'))).toBe(false);
  });

  it('estimates a session from its timeline, 45 s per reps set', () => {
    const [a, b] = fixtures.guideWorkout.guide.sessions;
    // 10 s ready, 4 rounds of 3 sets of reps and two 30 s rests, three 2 min rests between rounds.
    expect(estimatedSeconds(b!)).toBe(10 + 4 * (3 * 45 + 2 * 30) + 3 * 120);
    expect(estimatedSeconds(a!)).toBeGreaterThan(0);
  });
});

describe('the Perso hero of Aujourd’hui', () => {
  it('offers the next session of the most recent programme', async () => {
    open();
    const card = await hero();
    await waitFor(() => expect(card.textContent).toContain(`Séance B · ~19${NBSP}min`));
    expect(card).toHaveTextContent('Prochaine séance');
    expect(card).toHaveTextContent('Programme haut du corps');
    expect(within(card).getByRole('link', { name: /Commencer/ })).toHaveAttribute('href', '/lineup/workout/programme-haut-du-corps/1');
    expect(within(card).getByRole('link', { name: /Prochaine séance/ })).toHaveAttribute('href', '/lineup/guide/programme-haut-du-corps');
  });

  it('asks for the meal of the window when none is noted', async () => {
    at(LUNCH);
    open({ 'GET /hub/v1/meals': { body: { ...fixtures.mealsEmpty, date: '2026-11-26' } } });
    const card = await hero();
    await waitFor(() => expect(card.textContent).toContain(`Déjeuner${NNBSP}?`));
    expect(card).toHaveTextContent('Rien de noté pour ce repas.');
    expect(within(card).getByRole('link', { name: /Photo du repas/ })).toHaveAttribute('href', '/lineup/meals?new=photo');
    expect(within(card).getByRole('link', { name: 'Noter un repas' })).toHaveAttribute('href', '/lineup/meals?new=text');
  });

  it('never asks for a meal while the food journal is off on the hub', async () => {
    at(LUNCH);
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr'], features: ['guides', 'overview'] });
    const { calls } = open({ 'GET /hub/v1/meals': { body: { ...fixtures.mealsEmpty, date: '2026-11-26' } } });
    const card = await hero();
    await waitFor(() => expect(card).toHaveTextContent('Séance B'));
    expect(card.textContent).not.toContain('Déjeuner');
    expect(calls.some((call) => call.path.includes('/hub/v1/meals'))).toBe(false);
  });

  it('leaves the meal out once lunch is noted', async () => {
    at(LUNCH);
    open();
    const card = await hero();
    await waitFor(() => expect(card).toHaveTextContent('Séance B'));
    expect(card.textContent).not.toContain('Déjeuner');
  });

  it('resumes a cooking stepper left at a step', async () => {
    cookingStore.set({ 'poulet-riz-brocoli': { index: 3, total: 5, title: 'Poulet, riz et brocoli', kind: 'recipe', updated: Date.now() } });
    open();
    const card = await hero();
    await waitFor(() => expect(card).toHaveTextContent('Reprendre pas à pas'));
    expect(card).toHaveTextContent('Poulet, riz et brocoli');
    expect(card).toHaveTextContent('étape 4 sur 5');
    expect(within(card).getByRole('link', { name: /Reprendre$/ })).toHaveAttribute('href', '/lineup/guide/poulet-riz-brocoli?cook=1');
  });

  it('shows the soonest timer, and a ringing one with Arrêter', async () => {
    timersStore.set([timer({ key: 'free:a', label: 'Pâtes' }), timer({ key: 'free:b', label: 'Thé', end: Date.now() + 600_000 })]);
    cookingStore.set({ 'poulet-riz-brocoli': { index: 3, total: 5, title: 'Poulet, riz et brocoli', kind: 'recipe', updated: Date.now() } });
    open();
    const card = await hero();
    expect(card).toHaveTextContent('Minuteur');
    expect(card).toHaveTextContent('Pâtes');
    expect(card).toHaveTextContent('4:00 et 1 autre');
    expect(within(card).getByRole('link', { name: /Voir les minuteurs/ })).toHaveAttribute('href', '/lineup/timers');

    timersStore.set([timer({ key: 'free:b', label: 'Thé', done: true, end: null, remaining: 0 })]);
    await waitFor(() => expect(card).toHaveTextContent('Minuteur terminé'));
    expect(card).toHaveTextContent('C’est prêt.');
    await userEvent.click(within(card).getByRole('button', { name: /Arrêter/ }));
    expect(timers.list()).toEqual([]);
    await waitFor(() => expect(card).toHaveTextContent('Reprendre pas à pas'));
  });

  it('resumes a run saved less than 6 h ago, before anything else', async () => {
    savedRunStore.set(run());
    timersStore.set([timer({ key: 'free:a', label: 'Pâtes' })]);
    open();
    const card = await hero();
    expect(card).toHaveTextContent('Séance en cours');
    expect(card).toHaveTextContent('Reprendre · Séance A');
    expect(card).toHaveTextContent('étape 14 sur 42');
    expect(within(card).getByRole('link', { name: /^Reprendre$/ })).toHaveAttribute('href', '/lineup/workout/programme-haut-du-corps/0');
  });

  it('forgets a run older than 6 h', async () => {
    savedRunStore.set(run({ updated: Date.now() - 7 * 3_600_000 }));
    open();
    const card = await hero();
    await waitFor(() => expect(card).toHaveTextContent('Prochaine séance'));
  });

  it('stays out of Pro, and out of the way while nothing is known', async () => {
    open({}, 'pro');
    await screen.findByRole('heading', { level: 1, name: '10 choses t’attendent.' });
    expect(screen.queryByRole('region', { name: 'À la une en Perso' })).toBeNull();
  });

  it('leaves the next session to Sport when nothing is planned', async () => {
    open({ 'GET /hub/v1/overview': { body: withSchedule({ slots: [], tz: 'Europe/Paris', window: null }) } });
    await screen.findByRole('heading', { level: 1, name: '3 choses t’attendent.' });
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByRole('region', { name: 'À la une en Perso' })).toBeNull();
  });

  it('offers the next session on a planned day, from 2 h before', async () => {
    // Thursday 26 November, planned at 17:00 in Paris: from 15:00 to midnight.
    const window = { day: '2026-11-26', weekday: 4, time: '17:00', from: '2026-11-26T14:00:00Z', until: '2026-11-26T23:00:00Z' };
    open({ 'GET /hub/v1/overview': { body: withSchedule({ slots: [{ weekday: 4, time: '17:00' }], tz: 'Europe/Paris', window }) } });
    const card = await hero();
    await waitFor(() => expect(card).toHaveTextContent('Prochaine séance'));
    expect(card).toHaveTextContent('Séance B');
  });

  it('waits for the window of the next planned session', async () => {
    // Planned at 18:00: the window opens at 16:00, after the 15:35 of the test.
    const window = { day: '2026-11-26', weekday: 4, time: '18:00', from: '2026-11-26T15:00:00Z', until: '2026-11-26T23:00:00Z' };
    open({ 'GET /hub/v1/overview': { body: withSchedule({ slots: [{ weekday: 4, time: '18:00' }], tz: 'Europe/Paris', window }) } });
    await screen.findByRole('heading', { level: 1, name: '3 choses t’attendent.' });
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByRole('region', { name: 'À la une en Perso' })).toBeNull();
  });

  it('shows nothing when no programme, timer or meal applies', async () => {
    open({ 'GET /hub/v1/guides': { body: fixtures.guidesEmpty } });
    await screen.findByRole('heading', { level: 1, name: '3 choses t’attendent.' });
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByRole('region', { name: 'À la une en Perso' })).toBeNull();
  });
});
