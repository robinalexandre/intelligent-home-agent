import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SendAccounts } from '../../api/mailSend';
import { aboutStore } from '../../shared/assistant';
import { clone, fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';

const NOW = new Date('2026-11-26T14:35:00Z');
const ALL = ['reminders', 'followups', 'sentinel', 'autonomy', 'chat', 'mail_send'];

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
  aboutStore.set({ ...aboutStore.get(), features: ALL });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function open(path: string, routes: MockRoutes = {}) {
  signIn();
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/mail/send/accounts': { body: fixtures.mailSendAccounts },
    'GET /hub/v1/mail/send/activity': { body: fixtures.mailSendActivity },
    ...routes,
  });
  return { ...renderApp(path), calls };
}

const mailbox = (name: string) => screen.getByTestId(`mailbox-${name}`);

describe('Sending emails', () => {
  it('explains the tap, lists the mailboxes, the limits and the recent sends', async () => {
    open('/settings/mail-send');
    expect(await screen.findByRole('heading', { level: 1, name: 'Envoi des e-mails' })).toBeInTheDocument();
    expect(screen.getByText(/n’envoie un e-mail qu’après ton appui sur Envoyer/)).toBeInTheDocument();
    expect(await screen.findByRole('switch', { name: /Maison/ })).toBeChecked();
    expect(screen.getByRole('switch', { name: /Perso/ })).not.toBeChecked();
    const work = screen.getByRole('switch', { name: /Travail/ });
    expect(work).toBeDisabled();
    expect(work).toHaveAccessibleDescription(/Aucun serveur SMTP connu/);
    expect(within(mailbox('Maison')).getByText('sam@example.com')).toBeInTheDocument();
    expect(screen.getByText(/^Au plus 10 e-mails par heure · 10.s pour annuler après ton appui$/)).toBeInTheDocument();

    const sent = await screen.findByTestId('send-s_0123456789');
    expect(sent).toHaveTextContent('Commande 1042 à la librairie');
    expect(sent).toHaveTextContent('À Max Carter <max@example.com>');
    expect(sent).toHaveTextContent('Cc kim@example.com');
    expect(sent).toHaveTextContent(/Envoyé · il y a 15 min · Maison/);
    expect(sent).toHaveTextContent('1 pièce jointe · copie gardée dans Envoyés · brouillon mis à la corbeille');
    expect(screen.getByTestId('send-s_1a2b3c4d5e')).toHaveTextContent(/Annulé/);
    const failed = screen.getByTestId('send-s_9f8e7d6c5b');
    expect(failed).toHaveTextContent(/Échec/);
    expect(failed).toHaveTextContent('Le serveur SMTP a refusé l’adresse de l’expéditeur.');
    expect(screen.getByText('Les envois des 30 derniers jours.')).toBeInTheDocument();
  });

  it('turns sending on for a mailbox, by its name', async () => {
    const after = { ...fixtures.mailSendAccounts.accounts[1]!, send: true };
    const { calls } = open('/settings/mail-send', { 'PUT /hub/v1/mail/send/accounts/Perso': { body: { account: after } } });
    const perso = await screen.findByRole('switch', { name: /Perso/ });
    await userEvent.click(perso);
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    const put = calls.find((c) => c.method === 'PUT')!;
    expect(put.path).toBe('/hub/v1/mail/send/accounts/Perso');
    expect(put.body).toEqual({ send: true });
    expect(perso).toBeChecked();
  });

  it('encodes a mailbox name in the path', async () => {
    const accounts: SendAccounts = clone(fixtures.mailSendAccounts);
    accounts.accounts[0] = { ...accounts.accounts[0]!, name: 'Boîte pro/2' };
    const { calls } = open('/settings/mail-send', {
      'GET /hub/v1/mail/send/accounts': { body: accounts },
      'PUT /hub/v1/mail/send/accounts/Bo%C3%AEte%20pro%2F2': { body: { account: { ...accounts.accounts[0], send: false } } },
    });
    await userEvent.click(await screen.findByRole('switch', { name: /Boîte pro/ }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(calls.find((c) => c.method === 'PUT')!.path).toBe('/hub/v1/mail/send/accounts/Bo%C3%AEte%20pro%2F2');
  });

  it('puts the switch back and says why when the hub cannot send from the mailbox', async () => {
    open('/settings/mail-send', {
      'PUT /hub/v1/mail/send/accounts/Perso': {
        status: 409,
        body: { detail: 'No SMTP server known for this mailbox.', code: 'cannot_send' },
      },
    });
    const perso = await screen.findByRole('switch', { name: /Perso/ });
    await userEvent.click(perso);
    expect(await screen.findByText('Cette boîte ne peut pas envoyer d’e-mails depuis le hub.')).toBeInTheDocument();
    await waitFor(() => expect(perso).not.toBeChecked());
  });

  it('says so when the hub has the feature off', async () => {
    open('/settings/mail-send', {
      'GET /hub/v1/mail/send/accounts': { status: 404, body: { detail: 'Not found.', code: 'not_found' } },
      'GET /hub/v1/mail/send/activity': { status: 404, body: { detail: 'Not found.', code: 'not_found' } },
    });
    expect(await screen.findByRole('alert')).toHaveTextContent('L’envoi d’e-mails n’est pas en place sur le hub.');
  });

  it('shows an unknown status neutrally', async () => {
    const activity = clone(fixtures.mailSendActivity);
    activity.sends = [{ ...activity.sends[0]!, status: 'bounced', sent_copy: 'elsewhere', draft: null }];
    open('/settings/mail-send', { 'GET /hub/v1/mail/send/activity': { body: activity } });
    const row = await screen.findByTestId('send-s_0123456789');
    expect(row).toHaveTextContent(/État inconnu/);
    expect(row).toHaveTextContent('1 pièce jointe');
    expect(row).not.toHaveTextContent(/elsewhere/);
  });
});

describe('Sending emails in Réglages', () => {
  it('is offered by a hub that lists mail_send', async () => {
    open('/settings');
    const nav = await screen.findByRole('navigation', { name: 'Sam' });
    expect(within(nav).getByRole('link', { name: /Envoi des e-mails/ })).toHaveAttribute('href', '/lineup/settings/mail-send');
  });

  it('is hidden, and never asked, on a hub without it', async () => {
    aboutStore.set({ ...aboutStore.get(), features: ALL.filter((feature) => feature !== 'mail_send') });
    const { calls } = open('/settings');
    const nav = await screen.findByRole('navigation', { name: 'Sam' });
    expect(within(nav).queryByRole('link', { name: /Envoi des e-mails/ })).toBeNull();
    expect(calls.some((c) => c.path.startsWith('/hub/v1/mail/send'))).toBe(false);
  });

  it('lands on a short page, without calling the hub, when opened on a hub without it', async () => {
    aboutStore.set({ ...aboutStore.get(), features: ALL.filter((feature) => feature !== 'mail_send') });
    const { calls } = open('/settings/mail-send');
    expect(await screen.findByRole('heading', { name: 'Cette fonctionnalité est coupée sur ton hub' })).toBeInTheDocument();
    expect(calls.some((c) => c.path.startsWith('/hub/v1/mail/send'))).toBe(false);
  });
});
