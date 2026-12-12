/**
 * Backward compatibility, both ways (docs/compat.md): this app against the `/about` of an older
 * server, and against a newer one that says more than it knows.
 */

import { screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import aboutOf130 from '../test/responses/about-1.3.0.json';
import { fixtures } from '../test/fixtures';
import { mockFetch, renderApp, signIn } from '../test/renderApp';
import { aboutStore, apiLevel, offers, readAbout, serverVersion } from './assistant';

afterEach(() => {
  vi.unstubAllGlobals();
  aboutStore.clear();
});

describe('an older or a newer server', () => {
  it('reads a 1.3.0 server as API level 0 with no release, its features as it lists them', () => {
    const about = readAbout(aboutOf130);
    expect(about).not.toBeNull();
    aboutStore.set(about!);
    expect(apiLevel()).toBe(0);
    expect(serverVersion()).toBeNull();
    expect(offers('chat')).toBe(true);
    expect(offers('dev')).toBe(false);
    // Sending emails came later: an older server hides its settings, and its cards have no email.
    expect(offers('mail_send')).toBe(false);
    // Talking to a session from the app came later too: no composer, no new session, no badge.
    expect(offers('sessions_remote')).toBe(false);
  });

  it('takes the level and the release of a newer server, and ignores what it does not know', () => {
    const about = readAbout({ ...aboutOf130, api_level: 7, version: '9.1.0', later_field: { x: 1 } });
    expect(about).toEqual({ ...aboutOf130, api_level: 7, version: '9.1.0' });
  });

  it('keeps a level or a release it cannot read out', () => {
    expect(readAbout({ ...aboutOf130, api_level: '2', version: 'latest' })).toEqual(aboutOf130);
    expect(readAbout({ ...aboutOf130, api_level: -1, version: 3 })).toEqual(aboutOf130);
  });

  it('opens on a 1.3.0 server', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/overview': { body: fixtures.overview },
      'GET /hub/v1/about': { body: aboutOf130 },
    });
    renderApp('/today');
    const sidebar = await screen.findByRole('complementary', { name: 'Barre latérale' });
    expect(within(sidebar).getAllByRole('link').length).toBeGreaterThan(0);
  });
});
