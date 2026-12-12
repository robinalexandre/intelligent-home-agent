import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { aboutStore } from '../../shared/assistant';
import { clone, fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';

const NOW = new Date('2026-11-26T14:35:00Z');

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  aboutStore.set({ assistant_name: 'Assistant', languages: [] });
});

function open(routes: MockRoutes = {}) {
  signIn();
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/activity': { body: fixtures.activity },
    ...routes,
  });
  renderApp('/activity');
  return calls;
}

describe('Activity', () => {
  it('shows the week with its bars and a ring per goal', async () => {
    open();
    expect(await screen.findByRole('heading', { level: 1, name: 'Activité' })).toBeInTheDocument();
    expect(await screen.findByTestId('week-sessions')).toHaveTextContent('2 séances');

    const steps = screen.getByRole('list', { name: 'Pas' });
    const days = within(steps).getAllByRole('img');
    expect(days).toHaveLength(7);
    expect(days[2]).toHaveAccessibleName(/11\s800/);
    // Today and the days to come have no figure: empty, not zero.
    expect(days[3]).toHaveAccessibleName(/Pas de donnée/);
    expect(days[3]).toHaveClass('activity-bar--empty');
    expect(days[5]).toHaveClass('activity-bar--future');
    expect(days[2]!.querySelector('.activity-bar__fill')).toHaveStyle({ height: '100%' });
    expect(days[3]!.querySelector('.activity-bar__fill')).toHaveStyle({ height: '0%' });

    const sport = screen.getByTestId('goal-g0000000000a1');
    expect(sport).toHaveTextContent('Sport');
    expect(sport).toHaveTextContent('3 séances par semaine');
    expect(sport).toHaveTextContent('En bonne voie');
    expect(sport.querySelector('.goal-ring--on_track')).toHaveAttribute('data-fraction', '0.667');

    expect(screen.getByTestId('goal-g0000000000a2').querySelector('.goal-ring--behind')).not.toBeNull();
    expect(screen.getByTestId('goal-g0000000000a2')).toHaveTextContent('10');
    expect(screen.getByTestId('goal-g0000000000a3').querySelector('.goal-ring--done')).not.toBeNull();

    const weight = screen.getByTestId('goal-g0000000000a4');
    expect(weight.querySelector('.goal-ring')).toBeNull();
    expect(weight).toHaveTextContent('Atteindre 72 kg');
    expect(weight).toHaveTextContent('Pas de mesure');
  });

  it('offers only the metrics a source can measure, and no period for a body metric', async () => {
    open();
    await userEvent.click(await screen.findByRole('button', { name: 'Nouvel objectif' }));
    const dialog = await screen.findByRole('dialog');
    const metric = within(dialog).getByLabelText('Objectif');
    const options = within(metric).getAllByRole('option').map((option) => option.textContent);
    expect(options).toContain('Poids');
    expect(options).not.toContain('Masse grasse');

    expect(within(dialog).getByLabelText('Période')).toBeInTheDocument();
    await userEvent.selectOptions(metric, 'weight_kg');
    expect(within(dialog).queryByLabelText('Période')).toBeNull();
  });

  it('creates a goal and reads the activity again', async () => {
    let created = false;
    const calls = open({
      'GET /hub/v1/activity': () => ({ body: created ? { ...clone(fixtures.activity), goals: [] } : fixtures.activity }),
      'POST /hub/v1/goals': () => {
        created = true;
        return { status: 201, body: { goal: fixtures.activity.goals[0] } };
      },
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Nouvel objectif' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Cible'), '4');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Ajouter' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST' && call.path.startsWith('/hub/v1/goals'))).toBe(true));
    const post = calls.find((call) => call.method === 'POST')!;
    expect(post.body).toEqual({ metric: 'sessions', period: 'week', target: 4 });
    expect(post.headers.get('Idempotency-Key')).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(await screen.findByText(/Aucun objectif/)).toBeInTheDocument();
  });

  it('shows a 422 under its field and keeps the form open', async () => {
    open({
      'POST /hub/v1/goals': { status: 422, body: { detail: 'target must be at least 1.', code: 'invalid', field: 'target' } },
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Nouvel objectif' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Cible'), '0');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Ajouter' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('target must be at least 1.');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('edits and deletes a goal', async () => {
    const calls = open({
      'PUT /hub/v1/goals/g0000000000a1': { body: { goal: fixtures.activity.goals[0] } },
      'DELETE /hub/v1/goals/g0000000000a3': { status: 204 },
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Modifier Sport' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByLabelText('Objectif')).toBeDisabled();
    const target = within(dialog).getByLabelText('Cible');
    await userEvent.clear(target);
    await userEvent.type(target, '4');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'PUT')).toBe(true));
    expect(calls.find((call) => call.method === 'PUT')!.body).toEqual({ target: 4, label: 'Sport', period: 'week' });

    await userEvent.click(screen.getByRole('button', { name: /^Supprimer 3 séances|^Supprimer 3 jours/ }));
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Supprimer' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'DELETE')).toBe(true));
  });

  it('is left out of the sidebar and the routes when the server does not offer goals', async () => {
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr'], features: ['chat', 'guides', 'meals'] });
    const calls = open();
    expect(await screen.findByText(/turned off|coupé|désactivé|Objectifs/i)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Activité' })).toBeNull();
    expect(calls.some((call) => call.path.startsWith('/hub/v1/activity'))).toBe(false);
  });

  it('shares one sidebar line with Sport and links to it from the header', async () => {
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr'], features: ['chat', 'guides', 'meals', 'goals'] });
    open();
    expect(await screen.findByTestId('week-sessions')).toBeInTheDocument();
    const sidebar = screen.getByRole('complementary', { name: 'Barre latérale' });
    expect(within(sidebar).getAllByRole('link', { name: 'Sport et activité' })).toHaveLength(1);
    expect(within(sidebar).queryByRole('link', { name: 'Activité' })).toBeNull();
    expect(within(sidebar).getByRole('link', { name: 'Sport et activité' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Sport' })).toHaveAttribute('href', '/lineup/sport');
  });

  it('opens the week from the one line when the server has goals but no guides', async () => {
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr'], features: ['chat', 'goals'] });
    open();
    expect(await screen.findByTestId('week-sessions')).toBeInTheDocument();
    const sidebar = screen.getByRole('complementary', { name: 'Barre latérale' });
    expect(within(sidebar).getByRole('link', { name: 'Sport et activité' })).toHaveAttribute('href', '/lineup/activity');
    expect(screen.queryByRole('link', { name: 'Sport' })).toBeNull();
  });
});
