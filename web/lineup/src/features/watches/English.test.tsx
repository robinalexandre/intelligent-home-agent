import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { dataStrings, frenchLeft, inEnglish } from '../../test/english';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn } from '../../test/renderApp';

const NOW = new Date('2026-12-09T10:00:00Z');

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
  inEnglish();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const main = () => document.querySelector('main')!;

describe('Watches in English', () => {
  it('lists and opens a watch with the app’s English words around the sites’ own', async () => {
    const bike = fixtures.watchBike.watch;
    signIn();
    mockFetch({
      'GET /hub/v1/overview': { body: fixtures.overview },
      'GET /hub/v1/watches': { body: fixtures.watches },
      [`GET /hub/v1/watches/${bike.id}`]: { body: fixtures.watchBike },
      [`POST /hub/v1/watches/${bike.id}/seen`]: { body: { watch: fixtures.watches.watches[0] } },
    });
    renderApp(`/watch/${bike.id}`);
    expect(await screen.findByRole('heading', { level: 1, name: 'Watches' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { level: 2, name: bike.name })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Offers' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'When to tell you' })).toBeInTheDocument();
    expect(screen.getAllByText('Needs your computer').length).toBeGreaterThan(0);
    expect(frenchLeft(main(), dataStrings(fixtures.watches, fixtures.watchBike, fixtures.overview))).toEqual([]);

    await userEvent.click(screen.getByRole('button', { name: 'Delete' }));
    expect(await screen.findByRole('alertdialog')).toHaveTextContent('Delete this watch?');
  });
});
