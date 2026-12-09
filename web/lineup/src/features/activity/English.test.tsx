import { screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { dataStrings, frenchLeft, inEnglish } from '../../test/english';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn } from '../../test/renderApp';

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-11-26T14:35:00Z'));
  inEnglish();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('Activity in English', () => {
  it('draws the week and the goals with no French left', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/overview': { body: fixtures.overview },
      'GET /hub/v1/activity': { body: fixtures.activity },
    });
    renderApp('/activity');
    expect(await screen.findByRole('heading', { level: 1, name: 'Activity' })).toBeInTheDocument();
    const main = document.querySelector('main')!;
    expect(await within(main).findByText('This week')).toBeInTheDocument();
    expect(screen.getByTestId('week-sessions')).toHaveTextContent('2 sessions');
    expect(screen.getByTestId('goal-g0000000000a3')).toHaveTextContent('3 days with meals noted a week');
    expect(screen.getByTestId('goal-g0000000000a2')).toHaveTextContent('Behind');
    expect(frenchLeft(main, dataStrings(fixtures.activity, fixtures.overview))).toEqual([]);
  });
});
