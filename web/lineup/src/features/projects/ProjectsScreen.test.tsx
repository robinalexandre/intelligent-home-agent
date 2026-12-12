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

function open(path: string, routes: MockRoutes = {}) {
  signIn();
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/projects': { body: fixtures.projects },
    ...routes,
  });
  renderApp(path);
  return calls;
}

const sidebar = () => screen.getByRole('complementary', { name: 'Barre latérale' });

describe('Projects', () => {
  it('lists the plans of a space and, in Perso, the goals as measured projects', async () => {
    open('/projects?space=perso');
    expect(await screen.findByRole('heading', { level: 1, name: 'Projets' })).toBeInTheDocument();
    const plan = await screen.findByTestId('project-p0000000000a1');
    expect(plan).toHaveTextContent('Week in Lisbon');
    expect(plan).toHaveTextContent('2 étapes');
    expect(plan).toHaveTextContent('1 brouillon');
    expect(plan).toHaveTextContent('Prochaine étape');
    expect(screen.queryByTestId('project-p0000000000a2')).toBeNull();
    const goal = screen.getByTestId('project-g0000000000a1');
    expect(goal.querySelector('.goal-ring--on_track')).toHaveAttribute('data-fraction', '0.667');
  });

  it('shows a Pro plan and no goal in Pro', async () => {
    open('/projects?space=pro');
    expect(await screen.findByTestId('project-p0000000000a2')).toHaveTextContent('Office move');
    expect(screen.queryByTestId('project-p0000000000a1')).toBeNull();
    expect(screen.queryByTestId('project-g0000000000a1')).toBeNull();
  });

  it('has a Projects line in both spaces of the sidebar', async () => {
    open('/projects?space=perso');
    await screen.findByTestId('project-p0000000000a1');
    expect(within(sidebar()).getAllByRole('link', { name: 'Projets' })).toHaveLength(2);
  });

  it('is left out of the sidebar and the routes when the server does not offer projects', async () => {
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr'], features: ['chat', 'guides', 'goals'] });
    const calls = open('/projects?space=perso');
    expect((await screen.findAllByText(/turned off|coupé|désactivé/i)).length).toBeGreaterThan(0);
    expect(within(sidebar()).queryByRole('link', { name: 'Projets' })).toBeNull();
    expect(calls.some((call) => call.path.startsWith('/hub/v1/projects'))).toBe(false);
  });

  it('creates a plan with its steps as drafts', async () => {
    let created: unknown = null;
    const calls = open('/projects?space=perso', {
      'POST /hub/v1/projects': (init) => {
        created = JSON.parse(String(init.body));
        return { status: 201, body: { project: clone(fixtures.projects.projects[1]) } };
      },
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Nouveau projet' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Créer' }));
    expect(within(dialog).getByText('Complète ce champ.')).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText('Titre'), 'Trip to Rome');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Ajouter une étape' }));
    await userEvent.type(within(dialog).getByLabelText('Étape'), 'Book the train');
    await userEvent.type(within(dialog).getByLabelText('Jour'), '2027-01-10');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Créer' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST')).toBe(true));
    expect(created).toEqual({
      kind: 'plan',
      title: 'Trip to Rome',
      notes: '',
      space: 'perso',
      steps: [{ title: 'Book the train', on: '2027-01-10' }],
    });
  });
});

describe('A plan', () => {
  it('shows its steps and validates the drafts into reminders', async () => {
    const validated = clone(fixtures.projects.projects[1]) as unknown as { steps: { state: string; reminder: string | null }[] };
    validated.steps[1]!.state = 'validated';
    validated.steps[1]!.reminder = 'a-note';
    const calls = open('/project/p0000000000a1', {
      'POST /hub/v1/projects/p0000000000a1/validate': { body: { project: validated } },
    });
    expect(await screen.findByRole('heading', { level: 1, name: 'Week in Lisbon' })).toBeInTheDocument();
    expect(screen.getByTestId('step-s0000001')).toHaveTextContent('Rappel créé');
    expect(screen.getByTestId('step-s0000002')).toHaveTextContent('Brouillon');
    expect(screen.getByText(/ne réserve et ne paie jamais/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Valider 1 étape' }));
    await waitFor(() => expect(calls.some((call) => call.path.endsWith('/validate'))).toBe(true));
    expect(calls.find((call) => call.path.endsWith('/validate'))!.body).toEqual({
      step_ids: ['s0000002'],
      digests: { s0000002: '0123456789abcdef' },
      plan_digest: 'fedcba9876543210',
    });
  });

  it('lets the user untick a draft, and validates nothing with none ticked', async () => {
    open('/project/p0000000000a1');
    await screen.findByTestId('step-s0000002');
    const pick = screen.getByRole('checkbox', { name: /Valider « Choose a hotel »/ });
    expect(pick).toHaveAttribute('aria-checked', 'true');
    await userEvent.click(pick);
    expect(pick).toHaveAttribute('aria-checked', 'false');
    expect(screen.getByRole('button', { name: 'Valider 0 étape' })).toBeDisabled();
  });

  it('says so when a step changed since it was shown, and reads the plan again', async () => {
    const calls = open('/project/p0000000000a1', {
      'POST /hub/v1/projects/p0000000000a1/validate': {
        status: 409,
        body: { code: 'steps_changed', detail: 'The steps changed since they were shown.' },
      },
    });
    await screen.findByTestId('step-s0000002');
    await userEvent.click(screen.getByRole('button', { name: 'Valider 1 étape' }));
    expect(await screen.findByText(/Des étapes ont changé/)).toBeInTheDocument();
    await waitFor(() => expect(calls.filter((call) => call.path === '/hub/v1/projects' && call.method === 'GET').length).toBeGreaterThan(1));
  });

  it('marks a validated step done', async () => {
    const calls = open('/project/p0000000000a1', {
      'POST /hub/v1/projects/p0000000000a1/steps/s0000001/done': { body: { project: clone(fixtures.projects.projects[1]) } },
    });
    await screen.findByTestId('step-s0000001');
    await userEvent.click(screen.getByRole('checkbox', { name: /Marquer « Look at flights » comme faite/ }));
    await waitFor(() => expect(calls.some((call) => call.path.endsWith('/done'))).toBe(true));
    expect(calls.find((call) => call.path.endsWith('/done'))!.body).toEqual({ done: true });
  });

  it('cannot validate when the server has no notes repository', async () => {
    const answer = clone(fixtures.projects) as unknown as { reminders: boolean };
    answer.reminders = false;
    open('/project/p0000000000a1', { 'GET /hub/v1/projects': { body: answer } });
    await screen.findByTestId('step-s0000001');
    expect(screen.getByRole('button', { name: 'Valider 1 étape' })).toBeDisabled();
    expect(screen.getByText(/pas de dépôt de notes/)).toBeInTheDocument();
  });

  it('deletes the project after a confirmation', async () => {
    const calls = open('/project/p0000000000a1', {
      'DELETE /hub/v1/projects/p0000000000a1': { status: 204 },
    });
    await screen.findByTestId('step-s0000001');
    await userEvent.click(screen.getByRole('button', { name: 'Supprimer le projet' }));
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Supprimer le projet' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'DELETE')).toBe(true));
  });
});
