import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fixtures } from '../test/fixtures';
import { mockFetch, renderApp, signIn } from '../test/renderApp';
import { aboutStore, before, DEFAULT_ABOUT, offers, ofAssistant, readAbout, thatAssistant } from './assistant';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('the assistant', () => {
  it('elides before a vowel or a mute h only', () => {
    aboutStore.set({ assistant_name: 'Assistant', languages: ['fr'] });
    expect(ofAssistant()).toBe('d’Assistant');
    expect(thatAssistant()).toBe('qu’Assistant');
    aboutStore.set({ assistant_name: 'Hugo', languages: ['fr'] });
    expect(ofAssistant()).toBe('d’Hugo');
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr'] });
    expect(ofAssistant()).toBe('de Sam');
    expect(thatAssistant()).toBe('que Sam');
  });

  it('elides que, de, le and la before Alma, Hugo and Élise, never before Sam', () => {
    expect(before('que', 'Alma')).toBe('qu’Alma');
    expect(before('que', 'Sam')).toBe('que Sam');
    expect(before('que', 'Hugo')).toBe('qu’Hugo');
    expect(before('que', 'Élise')).toBe('qu’Élise');
    expect(before('de', 'Alma')).toBe('d’Alma');
    expect(before('de', 'Sam')).toBe('de Sam');
    expect(before('de', 'Élise')).toBe('d’Élise');
    expect(before('le', 'Hugo')).toBe('l’Hugo');
    expect(before('la', 'Élise')).toBe('l’Élise');
    expect(before('la', 'Sam')).toBe('la Sam');
  });

  it('offers every feature when the server does not list them', () => {
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr'] });
    expect(offers('dev')).toBe(true);
    aboutStore.set({ assistant_name: 'Sam', languages: ['fr'], features: ['meals'] });
    expect(offers('dev')).toBe(false);
    expect(offers('meals')).toBe(true);
  });

  it('keeps the default for an answer it cannot read', () => {
    expect(readAbout({ assistant_name: '  ', languages: [] })).toBeNull();
    expect(readAbout(null)).toBeNull();
    aboutStore.clear();
    expect(aboutStore.get()).toEqual(DEFAULT_ABOUT);
  });

  it('takes the name and the features from GET /about', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/overview': { body: fixtures.overview },
      'GET /hub/v1/about': { body: { assistant_name: 'Ada', languages: ['fr'], features: ['tasks', 'reminders'] } },
    });
    renderApp('/today');
    // A new name draws the app again: the sidebar is a new element.
    await waitFor(() =>
      expect(within(screen.getByRole('complementary', { name: 'Barre latérale' })).getByRole('link', { name: /Tâches d’Ada/ })).toBeInTheDocument(),
    );
    const sidebar = screen.getByRole('complementary', { name: 'Barre latérale' });
    expect(within(sidebar).queryByRole('link', { name: /Pull requests/ })).toBeNull();
    expect(within(sidebar).queryByRole('link', { name: /Handoffs/ })).toBeNull();
    expect(within(sidebar).getAllByRole('link', { name: /Rappels/ }).length).toBeGreaterThan(0);
  });

  it('keeps every part and the last name when the server has no /about', async () => {
    signIn();
    mockFetch({ 'GET /hub/v1/overview': { body: fixtures.overview } });
    renderApp('/today');
    const sidebar = await screen.findByRole('complementary', { name: 'Barre latérale' });
    expect(within(sidebar).getByRole('link', { name: /Pull requests/ })).toBeInTheDocument();
    expect(within(sidebar).getByRole('link', { name: /Tâches de Sam/ })).toBeInTheDocument();
  });
});
