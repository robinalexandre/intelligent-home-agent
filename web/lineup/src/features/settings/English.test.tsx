import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { FeatureState } from '../../api/features';
import { aboutStore } from '../../shared/assistant';
import { dataStrings, frenchLeft, inEnglish } from '../../test/english';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';

const NOW = new Date('2026-11-26T14:35:00Z');
const LANGUAGE_KEY = 'lineup.language.v1';

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function feature(name: string, label: string, extra: Partial<FeatureState> = {}): FeatureState {
  return {
    name,
    label,
    setting: name.toUpperCase(),
    on: true,
    default: true,
    served: true,
    switchable: true,
    missing: null,
    restart_needed: false,
    ...extra,
  };
}

const features = {
  features: [
    feature('push', 'Notifications', { on: false, served: false, switchable: false, missing: 'Il faut HUB_PUSH et ses clés.' }),
    feature('meals', 'Repas', { on: false, served: false, restart_needed: true }),
    feature('guides', 'Séances et recettes', { restart_needed: true }),
    feature('sentinel', 'Sentinelle', { switchable: false, missing: null }),
  ],
};

const bodies = [
  fixtures.overview,
  fixtures.devicePair,
  fixtures.followUps,
  fixtures.followUpsSettings,
  fixtures.sentinel,
  fixtures.sentinelDevices,
  fixtures.autonomy,
  features,
  fixtures.toConnect,
];

function open(path: string, routes: MockRoutes = {}) {
  signIn();
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/followups': { body: fixtures.followUps },
    'GET /hub/v1/followups/settings': { body: fixtures.followUpsSettings },
    'GET /hub/v1/sentinel': { body: fixtures.sentinel },
    'GET /hub/v1/sentinel/devices': { body: fixtures.sentinelDevices },
    'GET /hub/v1/autonomy': { body: fixtures.autonomy },
    'GET /hub/v1/features': { body: features },
    'GET /hub/v1/to-connect': { body: fixtures.toConnect },
    ...routes,
  });
  return { ...renderApp(path), calls };
}

const main = () => document.querySelector('main') as HTMLElement;
const french = (allow: string[] = []) => frenchLeft(main(), [...dataStrings(...bodies), 'PC'], allow);
const row = (id: string) => document.querySelector(`[data-testid="${id}"]`) as HTMLElement;

describe('Settings in English', () => {
  it('shows this device, its language and the assistant’s screens', async () => {
    inEnglish();
    open('/settings');
    expect(await screen.findByRole('heading', { level: 1, name: 'Settings' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Language' })).toHaveValue('en');
    expect(screen.getByRole('option', { name: 'Same as the hub (English)' })).toBeInTheDocument();
    expect(screen.getByText('Kept on this device only.')).toBeInTheDocument();
    expect(within(screen.getByRole('navigation', { name: 'Sam' })).getByRole('link', { name: /Follow-ups/ })).toBeInTheDocument();
    // Each language is named in its own words.
    expect(french(['Français'])).toEqual([]);
  });

  it('lists the features, what waits for a restart and what the server sets up', async () => {
    inEnglish();
    open('/settings/features');
    expect(await screen.findByRole('switch', { name: 'Repas' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1, name: 'Features' })).toBeInTheDocument();
    expect(screen.getByText('Hidden; Sam uses it until the server next starts.')).toBeInTheDocument();
    expect(await screen.findByRole('heading', { level: 2, name: '3 things to connect' })).toBeInTheDocument();
    expect(screen.getByText('Set them up here, in their group below, or run the setup assistant on the server again.')).toBeInTheDocument();
    // Served but not switchable from the app: on, never "to set up" nor a per-device sentence.
    const sentinel = row('feature-sentinel');
    expect(within(sentinel).getByText('On')).toBeInTheDocument();
    expect(within(row('feature-push')).getByText('To connect')).toBeInTheDocument();
    expect(screen.queryByText(/Settings › Notifications/)).toBeNull();
    expect(french()).toEqual([]);
  });

  it('says a feature is off on the hub on its own screen', async () => {
    inEnglish();
    aboutStore.set({ ...aboutStore.get(), features: ['reminders', 'followups', 'autonomy'] });
    open('/settings/sentinel');
    expect(await screen.findByRole('heading', { name: '“Sentinelle” is off on your hub' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'See the features' })).toBeInTheDocument();
    expect(french()).toEqual([]);
  });

  it('lists the follow-ups and opens the day picker', async () => {
    inEnglish();
    open('/settings/followups');
    await screen.findByText('Léa Martin');
    // The browser's own English ("en-US" here) dates the day.
    expect(row('followup-8').textContent).toMatch(/Waiting for a reply · Sam asks you on Sun, Nov 29/);
    expect(row('followup-9').textContent).toContain('Waiting for the email to go, then 5 days without a reply');
    expect(screen.getByRole('switch', { name: 'Follow up unanswered emails' })).toBeChecked();
    expect(french()).toEqual([]);

    await userEvent.click(within(row('followup-8')).getByRole('button', { name: 'Change the day' }));
    expect(screen.getByRole('dialog', { name: 'Change the day' })).toBeInTheDocument();
    expect(french()).toEqual([]);
  });

  it('shows the sentinel’s rules, alerts and devices, and the rename dialog', async () => {
    inEnglish();
    open('/settings/sentinel');
    await screen.findByTestId('device-BB:00:00:00:00:09');
    expect(screen.getByText('You’re at home, according to the departure check.')).toBeInTheDocument();
    expect(screen.getByText('The last check failed.')).toBeInTheDocument();
    expect(french()).toEqual([]);

    await userEvent.click(within(row('device-BB:00:00:00:00:09')).getByRole('button', { name: 'Rename' }));
    expect(within(screen.getByRole('dialog', { name: 'Rename' })).getByRole('textbox', { name: 'Your name for this device' })).toBeInTheDocument();
    expect(french()).toEqual([]);
  });

  it('shows the approvals, what is counted and what was declined, and the grant question', async () => {
    inEnglish();
    open('/settings/approvals');
    await screen.findByText('2/3 approvals');
    expect(row('grant-g_3f9a1c2b').textContent).toContain('Used 4 times, last yesterday');
    expect(screen.getByRole('combobox', { name: 'Offer after' })).toHaveValue('3');
    // The rules are the hub's own sentences, shown with a capital first.
    const rules = fixtures.autonomy.grants
      .map((grant) => grant.rule)
      .concat(fixtures.autonomy.counting.map((item) => item.rule), fixtures.autonomy.declined.map((item) => item.rule))
      .map((rule) => rule.charAt(0).toUpperCase() + rule.slice(1));
    expect(french(rules)).toEqual([]);

    await userEvent.click(screen.getByRole('button', { name: 'Allow' }));
    expect(screen.getByRole('alertdialog', { name: 'Allow without asking?' })).toBeInTheDocument();
    expect(french(rules)).toEqual([]);
  });
});

describe('Sending emails in English', () => {
  it('shows the mailboxes, the limits and the recent sends', async () => {
    inEnglish();
    open('/settings/mail-send', {
      'GET /hub/v1/mail/send/accounts': { body: fixtures.mailSendAccounts },
      'GET /hub/v1/mail/send/activity': { body: fixtures.mailSendActivity },
    });
    expect(await screen.findByRole('heading', { level: 1, name: 'Sending emails' })).toBeInTheDocument();
    expect(await screen.findByRole('switch', { name: /Perso/ })).not.toBeChecked();
    expect(screen.getByText('At most 10 emails an hour · 10 s to cancel after your tap')).toBeInTheDocument();
    expect(row('send-s_0123456789')).toHaveTextContent('Sent · 15 min ago · Maison');
    expect(row('send-s_9f8e7d6c5b')).toHaveTextContent('Failed');
    expect(frenchLeft(main(), [...dataStrings(...bodies, fixtures.mailSendAccounts, fixtures.mailSendActivity), 'PC'])).toEqual([]);
  });

  it('is linked from Settings', async () => {
    inEnglish();
    open('/settings');
    expect(await screen.findByRole('link', { name: /Sending emails/ })).toBeInTheDocument();
  });
});

describe('the language picker', () => {
  it('switches the app to English at once, keeps it on this device, and follows the hub again', async () => {
    open('/settings');
    const picker = await screen.findByRole('combobox', { name: 'Langue' });
    expect(picker).toHaveValue('');
    expect(screen.getByRole('option', { name: 'Celle du hub (Français)' })).toBeInTheDocument();

    await userEvent.selectOptions(picker, 'en');
    expect(await screen.findByRole('heading', { level: 1, name: 'Settings' })).toBeInTheDocument();
    expect(window.localStorage.getItem(LANGUAGE_KEY)).toBe('"en"');
    expect(document.documentElement.lang).toBe('en');

    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Language' }), '');
    expect(await screen.findByRole('heading', { level: 1, name: 'Réglages' })).toBeInTheDocument();
    expect(window.localStorage.getItem(LANGUAGE_KEY)).toBeNull();
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Langue' })).toHaveValue(''));
  });

  it('names the browser’s language while the hub has not said its own', async () => {
    inEnglish();
    aboutStore.set({ ...aboutStore.get(), languages: [] });
    open('/settings');
    expect(await screen.findByRole('option', { name: /^Same as the browser \(/ })).toBeInTheDocument();
  });
});
