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

describe('Projects in English', () => {
  it('draws the list and a plan with no French left', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/overview': { body: fixtures.overview },
      'GET /hub/v1/projects': { body: fixtures.projects },
    });
    renderApp('/projects?space=perso');
    expect(await screen.findByRole('heading', { level: 1, name: 'Projects' })).toBeInTheDocument();
    const main = document.querySelector('main')!;
    expect(await within(main).findByTestId('project-p0000000000a1')).toHaveTextContent('2 steps · 1 draft · 1 reminder');
    expect(frenchLeft(main, dataStrings(fixtures.projects, fixtures.overview))).toEqual([]);
  });

  it('draws a plan with no French left', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/overview': { body: fixtures.overview },
      'GET /hub/v1/projects': { body: fixtures.projects },
    });
    renderApp('/project/p0000000000a1');
    expect(await screen.findByRole('heading', { level: 1, name: 'Week in Lisbon' })).toBeInTheDocument();
    const main = document.querySelector('main')!;
    expect(within(main).getByRole('button', { name: 'Validate 1 step' })).toBeInTheDocument();
    expect(frenchLeft(main, dataStrings(fixtures.projects, fixtures.overview))).toEqual([]);
  });
});
