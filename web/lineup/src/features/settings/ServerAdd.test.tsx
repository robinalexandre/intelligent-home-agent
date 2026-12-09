import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { FeatureList, FeatureState, ServerJob, ServerParts } from '../../api/features';
import { mockFetch, renderApp, signIn } from '../../test/renderApp';
import features from '../../test/responses/features.json';

afterEach(() => {
  vi.unstubAllGlobals();
});

const ABOUT = { assistant_name: 'Sam', languages: ['fr'], features: ['devices', 'settings', 'server_bricks'], api_level: 6 };
const CONFIRM =
  'Cela ajoute la base de connaissances à ton serveur : environ 900 Mo à télécharger, puis le serveur redémarre (quelques minutes). S’il ne répond pas ensuite, tout revient comme avant.';

function withAdd(): FeatureList {
  const list = structuredClone(features) as unknown as FeatureList;
  const kb = list.features.find((f) => f.name === 'kb') as FeatureState;
  kb.server_add = { kind: 'brick', name: 'kb', label: 'la base de connaissances', download_mb: 900, confirm: CONFIRM };
  return list;
}

function job(state: string, label: string, final = false, reason: string | null = null): ServerJob {
  return {
    id: 'a1b2c3d4',
    kind: 'brick',
    name: 'kb',
    label: 'la base de connaissances',
    on: true,
    state,
    state_label: label,
    final,
    reason,
    reason_text: reason ? 'Le serveur n’a pas répondu après le changement.' : null,
    steps: [],
    started_at: '2026-12-09T10:00:00Z',
    at: '2026-12-09T10:00:00Z',
  };
}

function parts(current: ServerJob | null): ServerParts {
  return { mode: 'supervisor', available: true, items: [], job: current, busy: false, manual: null };
}

async function openKb(): Promise<HTMLElement> {
  await userEvent.click(await screen.findByRole('button', { name: /Ce qu'il apprend de vous/ }));
  return document.querySelector('[data-testid="feature-kb"]') as HTMLElement;
}

describe('a part added to the server from the app', () => {
  it('asks first, says what it downloads, then follows the job until the server answers', async () => {
    signIn();
    const answers: (ServerParts | 'down')[] = [parts(null)];
    const calls = mockFetch({
      'GET /hub/v1/about': { body: ABOUT },
      'GET /hub/v1/features': () => ({ body: withAdd() }),
      'GET /hub/v1/server/bricks': () => {
        const next = answers.length > 1 ? answers.shift()! : answers[0]!;
        return next === 'down' ? { status: 502, body: { detail: 'Bad gateway', code: 'unavailable' } } : { body: next };
      },
      'POST /hub/v1/server/bricks': () => ({ status: 202, body: { job: job('preparing', 'Préparation') } }),
    });
    renderApp('/settings/features');
    const kb = await openKb();
    await userEvent.click(within(kb).getByRole('button', { name: 'Ajouter au serveur : Base de connaissances' }));
    const dialog = await screen.findByRole('alertdialog', { name: 'Ajouter au serveur ?' });
    expect(dialog).toHaveTextContent('environ 900 Mo à télécharger');
    // Nothing is asked before the confirmation.
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
    answers.splice(0, answers.length, parts(job('pulling', 'Téléchargement')), 'down', parts(job('done', 'Terminé', true)));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Ajouter' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ kind: 'brick', name: 'kb', on: true, confirmed: true });
    const progress = await within(kb.parentElement!).findByTestId('server-job');
    expect(progress).toHaveTextContent('Sur le serveur');
    expect(within(kb).queryByRole('button', { name: /Ajouter au serveur/ })).toBeNull();
    expect(await screen.findByText('Le serveur redémarre…', {}, { timeout: 8000 })).toBeInTheDocument();
    // The narrow no-break space before ":" reads as a space once the text is normalized.
    expect(await screen.findByText('Base de connaissances : ajouté au serveur', {}, { timeout: 12000 })).toBeInTheDocument();
  }, 30000);

  it('says why it went back as it was', async () => {
    signIn();
    let posted = false;
    mockFetch({
      'GET /hub/v1/about': { body: ABOUT },
      'GET /hub/v1/features': () => ({ body: withAdd() }),
      'GET /hub/v1/server/bricks': () => ({
        body: parts(posted ? job('rolled_back', 'Remis comme avant', true, 'unhealthy') : null),
      }),
      'POST /hub/v1/server/bricks': () => {
        posted = true;
        return { status: 202, body: { job: job('preparing', 'Préparation') } };
      },
    });
    renderApp('/settings/features');
    const kb = await openKb();
    await userEvent.click(within(kb).getByRole('button', { name: /Ajouter au serveur/ }));
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Ajouter' }));
    const progress = await within(kb.parentElement!).findByTestId('server-job', {}, { timeout: 6000 });
    await waitFor(() => expect(progress).toHaveTextContent('Remis comme avant'), { timeout: 6000 });
    expect(progress).toHaveTextContent('Le serveur n’a pas répondu après le changement.');
  }, 15000);

  it('shows nothing new for an older hub', async () => {
    signIn();
    const calls = mockFetch({
      'GET /hub/v1/about': { body: { ...ABOUT, features: ['devices', 'settings'], api_level: 5 } },
      'GET /hub/v1/features': { body: features },
    });
    renderApp('/settings/features');
    const kb = await openKb();
    expect(within(kb).getByText(/compose\/kb\.yml/)).toBeInTheDocument();
    expect(within(kb).queryByRole('button', { name: /Ajouter au serveur/ })).toBeNull();
    expect(calls.some((c) => c.path.startsWith('/hub/v1/server/bricks'))).toBe(false);
  });
});
