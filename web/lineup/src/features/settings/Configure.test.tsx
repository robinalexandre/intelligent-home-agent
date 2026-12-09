import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { FeatureList, FeatureSheet, FeatureState } from '../../api/features';
import { mockFetch, renderApp, signIn } from '../../test/renderApp';
import features from '../../test/responses/features.json';
import telegramSheet from '../../test/responses/feature-settings-telegram.json';
import haSheet from '../../test/responses/feature-settings-home-assistant.json';
import { changesOf, localProblem } from './ConfigureSheet';
import { featureKind, hasSwitch, needsSetUp } from './featureList';

afterEach(() => {
  vi.unstubAllGlobals();
});

const ABOUT = { assistant_name: 'Sam', languages: ['fr'], features: ['devices', 'settings'], api_level: 5 };
const list = features as unknown as FeatureList;
const byName = (name: string) => list.features.find((f) => f.name === name) as FeatureState;
const TOKEN = '123456789:AAH-secret-bot-token-0123456789abcdef';

async function openGroup(name: RegExp) {
  await userEvent.click(await screen.findByRole('button', { name }));
}

describe('a feature turned on and set up from the app', () => {
  it('reads each row: a switch and Configure where the hub has a sheet', () => {
    const telegram = byName('telegram');
    expect(featureKind(telegram)).toBe('off');
    expect(hasSwitch(telegram) && needsSetUp(telegram)).toBe(true);
    const ha = byName('home_assistant');
    expect(featureKind(ha)).toBe('on');
    expect(needsSetUp(ha)).toBe(false);
    // An older hub: no sheet, as before.
    const { configure: _, ...old } = telegram;
    expect(featureKind({ ...old, configure: undefined })).toBe('connect');
    expect(hasSwitch({ ...old, configure: undefined })).toBe(false);
  });

  it('turns Telegram on through its sheet: the token is sent once and never shown', async () => {
    signIn();
    let saved = false;
    const calls = mockFetch({
      'GET /hub/v1/about': { body: ABOUT },
      'GET /hub/v1/features': () => ({ body: list }),
      'GET /hub/v1/features/telegram/settings': () => ({ body: telegramSheet }),
      'PUT /hub/v1/features/telegram/settings': () => {
        saved = true;
        const settings = structuredClone(telegramSheet.settings) as FeatureSheet;
        settings.fields[0]!.set = true;
        settings.configured = true;
        return {
          body: {
            settings,
            feature: { ...byName('telegram'), missing: null, switchable: true, restart_needed: true, configure: { ...byName('telegram').configure, configured: true } },
          },
        };
      },
      'PUT /hub/v1/features/telegram': () => ({
        body: { feature: { ...byName('telegram'), on: true, missing: null, switchable: true, restart_needed: true } },
      }),
    });
    renderApp('/settings/features');
    await openGroup(/Où lui parler/);
    const row = document.querySelector('[data-testid="feature-telegram"]') as HTMLElement;
    expect(within(row).getByText('Un bot créé avec @BotFather et ton identifiant de discussion.')).toBeInTheDocument();
    const toggle = within(row).getByRole('switch', { name: 'Telegram' });
    expect(toggle).not.toBeChecked();
    // On, it first needs its sheet: the switch opens it.
    await userEvent.click(toggle);
    const sheet = await screen.findByRole('dialog', { name: 'Telegram' });
    const save = within(sheet).getByRole('button', { name: 'Enregistrer' });
    expect(save).toBeDisabled();
    await userEvent.type(within(sheet).getByLabelText('Jeton du bot'), TOKEN);
    await userEvent.type(within(sheet).getByLabelText(/Tes identifiants de discussion/), '42{Enter}');
    expect(within(sheet).getByText('42')).toBeInTheDocument();
    await userEvent.click(save);
    await waitFor(() => expect(saved).toBe(true));
    const put = calls.find((c) => c.method === 'PUT' && c.path.startsWith('/hub/v1/features/telegram/settings'));
    expect(put?.body).toEqual({ values: { TELEGRAM_BOT_TOKEN: TOKEN, TELEGRAM_CHAT_IDS: [42] }, remove: [] });
    expect(put?.headers.get('Accept-Language')).toBe('fr');
    // Saved from the switch: then turned on.
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT' && c.path === '/hub/v1/features/telegram?lang=fr')).toBe(true));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(document.body.textContent).not.toContain(TOKEN);
  });

  it('shows a secret as set, replaces or keeps it, and puts the server’s error under its field', async () => {
    signIn();
    const calls = mockFetch({
      'GET /hub/v1/about': { body: ABOUT },
      'GET /hub/v1/features': { body: list },
      'GET /hub/v1/features/home_assistant/settings': { body: haSheet },
      'PUT /hub/v1/features/home_assistant/settings': {
        status: 422,
        body: { detail: 'L’adresse a changé : saisis à nouveau la clé pour la nouvelle.', code: 'invalid', field: 'HA_TOKEN' },
      },
      'POST /hub/v1/features/home_assistant/test': { body: { ok: true, message: 'Ça marche.' } },
    });
    renderApp('/settings/features');
    await openGroup(/Maison et voiture/);
    const row = document.querySelector('[data-testid="feature-home_assistant"]') as HTMLElement;
    await userEvent.click(within(row).getByRole('button', { name: 'Configurer Home Assistant' }));
    const sheet = await screen.findByRole('dialog', { name: 'Home Assistant' });
    const secret = within(sheet).getByTestId('setting-HA_TOKEN');
    expect(within(secret).getByText('•••• enregistrée')).toBeInTheDocument();
    // Required: no Remove, a Replace.
    expect(within(secret).queryByRole('button', { name: 'Retirer' })).toBeNull();
    // A test with what is kept sends nothing secret.
    await userEvent.click(within(sheet).getByRole('button', { name: 'Tester la connexion' }));
    expect(await within(sheet).findByText('Ça marche.')).toBeInTheDocument();
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ values: {} });
    // A new address without the key: the hub asks for it again, under the key.
    const url = within(sheet).getByLabelText('Adresse');
    await userEvent.clear(url);
    await userEvent.type(url, 'http://192.168.1.99:8123');
    await userEvent.click(within(sheet).getByRole('button', { name: 'Enregistrer' }));
    expect(await within(secret).findByRole('alert')).toHaveTextContent('saisis à nouveau la clé');
    expect(within(secret).getByLabelText(/Jeton d'accès longue durée/)).toHaveAttribute('type', 'password');
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ values: { HA_URL: 'http://192.168.1.99:8123' }, remove: [] });
  });

  it('checks a required field and a number range before sending', () => {
    const sheet = telegramSheet.settings as unknown as FeatureSheet;
    expect(localProblem(sheet, { TELEGRAM_CHAT_IDS: [42] }, new Set())).toEqual({ field: 'TELEGRAM_BOT_TOKEN', text: 'Ce champ est nécessaire.' });
    const numbers: FeatureSheet = {
      ...sheet,
      fields: [{ key: 'MINUTES', kind: 'number', label: 'Minutes', help: null, required: true, from: null, value: 5, minimum: 1, maximum: 240 }],
    };
    expect(localProblem(numbers, { MINUTES: '999' }, new Set())?.text).toBe('Un nombre de 1 à 240.');
    expect(changesOf(numbers, { MINUTES: '30' }, new Set())).toEqual({ values: { MINUTES: 30 }, remove: [] });
    // A secret left empty is never sent.
    expect(changesOf(sheet, { TELEGRAM_BOT_TOKEN: '' }, new Set())).toEqual({ values: {}, remove: [] });
  });

  it('offers the restart the hub can do, after a confirmation', async () => {
    signIn();
    const calls = mockFetch({
      'GET /hub/v1/about': { body: ABOUT },
      'GET /hub/v1/features': { body: list },
      'POST /hub/v1/restart': { status: 202, body: { restarting: true } },
    });
    renderApp('/settings/features');
    const banner = await screen.findByTestId('restart-banner');
    expect(banner).toHaveTextContent('Des changements attendent le redémarrage du serveur.');
    await userEvent.click(within(banner).getByRole('button', { name: 'Redémarrer' }));
    const confirm = await screen.findByRole('alertdialog', { name: /Redémarrer le serveur\s\?/ });
    await userEvent.click(within(confirm).getByRole('button', { name: 'Redémarrer' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path.startsWith('/hub/v1/restart'))).toBe(true));
    expect(await screen.findByText('Le serveur redémarre…')).toBeInTheDocument();
  });

  it('says why the app cannot turn on what only the server decides', async () => {
    signIn();
    mockFetch({ 'GET /hub/v1/about': { body: ABOUT }, 'GET /hub/v1/features': { body: list } });
    renderApp('/settings/features');
    await openGroup(/Ce qu'il apprend de vous/);
    const kb = document.querySelector('[data-testid="feature-kb"]') as HTMLElement;
    expect(within(kb).getByText(/compose\/kb\.yml/)).toBeInTheDocument();
    expect(within(kb).queryByRole('switch')).toBeNull();
    expect(within(kb).queryByRole('button', { name: /Configurer/ })).toBeNull();
  });
});
