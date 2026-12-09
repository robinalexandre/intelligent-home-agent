import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { emailOf, type CardItem, type ChatMessage, type Thread } from '../../api/chat';
import { clone, fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';
import { fileKind } from './chatModel';
import { message } from './testing';
import { chatTiming } from './useChat';

const NOW = new Date('2026-11-26T14:35:00Z');
const HOLD = 'h_0123456789ab';
const DIGEST = '9b2f6c1d0e8a4f7b3c5d2e1f0a9b8c7d6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a1b';

const THREAD: Thread = {
  id: 'lineup',
  label: 'Lineup',
  working: false,
  turn: null,
  since: null,
  progress: null,
  pending: 2,
  voice: { transcription: true, replies: false, max_seconds: 300 },
};

const card = () => clone(fixtures.chatEmailCard);
const mailItem = () => card().items[0]!;
const fileItem = () => card().items[1]!;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
  chatTiming.retryMs = 1;
  chatTiming.pollMs = 60_000;
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  chatTiming.retryMs = 1000;
  chatTiming.pollMs = 3000;
});

function open(items: CardItem[] = card().items, routes: MockRoutes = {}) {
  signIn();
  const messages: ChatMessage[] = [
    message(11, { role: 'user', kind: 'text', text: 'Envoie la commande à Max', device: 'd_1' }),
    { ...card(), items },
  ];
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/chat': { body: { thread: THREAD, threads: [THREAD] } },
    'GET /hub/v1/chat/messages': { body: { messages, before: null } },
    'GET /hub/v1/chat/proposals': { body: { proposals: [] } },
    ...routes,
  });
  return { ...renderApp('/chat'), calls };
}

const emailRegion = () => screen.findByRole('region', { name: 'E-mail à envoyer : Commande 1042 à la librairie' });
const unfold = (email: HTMLElement) => userEvent.click(within(email).getByRole('button', { name: 'Afficher plus' }));
const outcome = (fields: Record<string, unknown>) => ({
  body: { outcome: { thread: 'lineup', done: [], failed: [], declined: [], message: null, ...fields } },
});

describe('an email to send in the card', () => {
  it('shows the email as it will go: who, the subject, the text and its files', async () => {
    open();
    const email = await emailRegion();
    const fields = within(email).getAllByRole('term').map((term) => [term.textContent, term.nextElementSibling?.textContent]);
    expect(fields).toEqual([
      ['De', 'Sam Lee <sam@example.com>'],
      ['À', 'max@example.com, lea@example.com'],
      ['Cc', 'kim@example.com'],
      ['Cci', 'archives@example.com'],
      ['Objet', 'Commande 1042 à la librairie'],
    ]);
    expect(within(email).getByText('4 destinataires')).toBeInTheDocument();
    expect(within(email).getByText('Boîte Maison')).toBeInTheDocument();
    const text = within(email).getByText(/Merci pour ta commande/);
    // Line breaks are kept as the email has them.
    expect(text.textContent).toBe(emailOf(mailItem())!.preview);
    expect(text.textContent).toContain('Bonjour Max,\n\nMerci');
    expect(text).toHaveClass('email-view__text--clamped');
    await userEvent.click(within(email).getByRole('button', { name: 'Afficher plus' }));
    expect(text).not.toHaveClass('email-view__text--clamped');
    expect(within(email).getByRole('button', { name: 'Afficher moins' })).toHaveAttribute('aria-expanded', 'true');
    const files = within(email).getByRole('list', { name: 'Pièces jointes' });
    expect(within(files).getByRole('listitem')).toHaveTextContent('recu-1042.pdfPDF47 Ko');
    // Its own buttons, no checkbox: the card's selection holds the other action only.
    expect(within(email).queryByRole('checkbox')).toBeNull();
    expect(within(email).getByRole('button', { name: 'Envoyer' })).toBeEnabled();
    expect(within(email).getByRole('button', { name: 'Ne pas envoyer' })).toBeEnabled();
  });

  it('keeps the card’s warning about what was read, and counts the email among what waits', async () => {
    open();
    await emailRegion();
    const region = screen.getByRole('region', { name: /2 actions attendent ton accord/ });
    expect(within(region).getByRole('note')).toHaveTextContent(/contenu écrit par d’autres/);
    expect(within(region).getAllByRole('checkbox')).toHaveLength(1);
  });

  it('sends this email alone, by its number and rev, and says what the hub answered', async () => {
    const { calls } = open(undefined, {
      'POST /hub/v1/chat/proposals/approve': outcome({
        done: [{ number: 1, summary: 'Envoyer', note: 'Envoi dans 10 s : tu peux encore annuler.' }],
      }),
    });
    const email = await emailRegion();
    await unfold(email);
    await userEvent.click(within(email).getByRole('button', { name: 'Envoyer' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/hub/v1/chat/proposals/approve')).toBe(true));
    expect(calls.find((c) => c.path === '/hub/v1/chat/proposals/approve')!.body).toEqual({
      thread: 'lineup',
      items: [{ number: 1, rev: mailItem().rev, email: DIGEST }],
    });
    expect(await within(email).findByText('Envoi dans 10 s : tu peux encore annuler.')).toBeInTheDocument();
    expect(within(email).queryByRole('button', { name: 'Envoyer' })).toBeNull();
  });

  it('waits for the whole text to be unfolded once when the email comes from what others wrote', async () => {
    const { calls } = open(undefined, { 'POST /hub/v1/chat/proposals/approve': outcome({}) });
    const email = await emailRegion();
    const send = within(email).getByRole('button', { name: 'Envoyer' });
    expect(send).toBeDisabled();
    expect(send).toHaveAccessibleDescription(/Affiche tout l’e-mail avant de l’envoyer/);
    await unfold(email);
    expect(send).toBeEnabled();
    expect(within(email).queryByText(/Affiche tout l’e-mail/)).toBeNull();
    // Folded again, it stays allowed: the text was read whole once.
    await userEvent.click(within(email).getByRole('button', { name: 'Afficher moins' }));
    expect(send).toBeEnabled();
    await userEvent.click(send);
    await waitFor(() => expect(calls.some((c) => c.path === '/hub/v1/chat/proposals/approve')).toBe(true));
  });

  it('keeps Send open on a folded text the user asked for themselves, or a short one', async () => {
    open([{ ...mailItem(), read: 'none' }]);
    const asked = await emailRegion();
    expect(within(asked).getByRole('button', { name: 'Afficher plus' })).toHaveAttribute('aria-expanded', 'false');
    expect(within(asked).getByRole('button', { name: 'Envoyer' })).toBeEnabled();
    expect(within(asked).queryByText(/Affiche tout l’e-mail/)).toBeNull();
  });

  it('keeps Send open on a short text from what others wrote: nothing is folded', async () => {
    const short = { ...(mailItem().email as Record<string, unknown>), preview: 'Bonjour Max,\n\nÀ jeudi.' };
    open([{ ...mailItem(), email: short }]);
    const email = await emailRegion();
    expect(within(email).queryByRole('button', { name: 'Afficher plus' })).toBeNull();
    expect(within(email).getByRole('button', { name: 'Envoyer' })).toBeEnabled();
  });

  it('shows the hub’s refusal of this one email', async () => {
    open(undefined, {
      'POST /hub/v1/chat/proposals/approve': outcome({
        failed: [{ number: 1, summary: 'Envoyer', error: 'Sending is off for this mailbox.' }],
      }),
    });
    const email = await emailRegion();
    await unfold(email);
    await userEvent.click(within(email).getByRole('button', { name: 'Envoyer' }));
    expect(await within(email).findByRole('alert')).toHaveTextContent('Sending is off for this mailbox.');
    expect(within(email).getByRole('button', { name: 'Envoyer' })).toBeEnabled();
  });

  it('declines this email alone', async () => {
    const { calls } = open(undefined, { 'POST /hub/v1/chat/proposals/decline': outcome({ declined: [1] }) });
    const email = await emailRegion();
    await userEvent.click(within(email).getByRole('button', { name: 'Ne pas envoyer' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/hub/v1/chat/proposals/decline')).toBe(true));
    expect(calls.find((c) => c.path === '/hub/v1/chat/proposals/decline')!.body).toEqual({
      thread: 'lineup',
      items: [{ number: 1, rev: mailItem().rev }],
    });
    expect(await within(email).findByText('Refusée')).toBeInTheDocument();
  });

  it('is never part of Accept all nor of the selection', async () => {
    const { calls } = open(undefined, { 'POST /hub/v1/chat/proposals/approve': outcome({}) });
    await emailRegion();
    const region = screen.getByRole('region', { name: /2 actions attendent ton accord/ });
    await userEvent.click(within(region).getByRole('button', { name: 'Tout accepter' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/hub/v1/chat/proposals/approve')).toBe(true));
    expect(calls.find((c) => c.path === '/hub/v1/chat/proposals/approve')!.body).toEqual({
      thread: 'lineup',
      items: [{ number: 2, rev: fileItem().rev }],
    });
    expect(within(region).getByRole('button', { name: 'Accepter la sélection (1)' })).toBeInTheDocument();
  });

  it('shows no selection buttons when the card holds only emails', async () => {
    open([mailItem()]);
    const email = await emailRegion();
    const region = screen.getByRole('region', { name: /1 action attend ton accord/ });
    expect(within(region).queryByRole('button', { name: 'Tout accepter' })).toBeNull();
    expect(within(region).queryByText('Ctrl Entrée accepte la sélection')).toBeNull();
    expect(within(email).getByRole('button', { name: 'Envoyer' })).toBeInTheDocument();
  });
});

describe('a send held after the tap', () => {
  const held = (seconds: number): CardItem => ({
    ...mailItem(),
    status: 'running',
    note: 'Envoi dans 10 s : tu peux encore annuler.',
    hold: HOLD,
    undo_until: new Date(NOW.getTime() + seconds * 1000).toISOString(),
  });

  it('counts down, and cancels the send', async () => {
    const { calls } = open([held(8)], {
      [`POST /hub/v1/mail/send/holds/${HOLD}/cancel`]: { body: { hold: { id: HOLD, state: 'cancelled' } } },
    });
    const email = await emailRegion();
    expect(within(email).getByRole('timer').textContent).toBe('Envoi dans 8 s');
    expect(within(email).queryByRole('button', { name: 'Envoyer' })).toBeNull();
    await userEvent.click(within(email).getByRole('button', { name: 'Annuler l’envoi' }));
    await waitFor(() => expect(calls.some((c) => c.path === `/hub/v1/mail/send/holds/${HOLD}/cancel`)).toBe(true));
    const cancel = calls.find((c) => c.path === `/hub/v1/mail/send/holds/${HOLD}/cancel`)!;
    expect(cancel.method).toBe('POST');
    expect(cancel.body).toEqual({});
    expect(await within(email).findByRole('status')).toHaveTextContent(/^Annulé.: rien n’est parti\.$/);
    expect(within(email).queryByRole('button', { name: 'Annuler l’envoi' })).toBeNull();
  });

  it('says the email already left when the hub answers too late', async () => {
    open([held(3)], {
      [`POST /hub/v1/mail/send/holds/${HOLD}/cancel`]: {
        status: 409,
        body: { detail: 'The email was sent already.', code: 'too_late' },
      },
    });
    const email = await emailRegion();
    await userEvent.click(within(email).getByRole('button', { name: 'Annuler l’envoi' }));
    expect(await within(email).findByRole('status')).toHaveTextContent('Déjà envoyé');
    expect(within(email).queryByRole('alert')).toBeNull();
  });

  it('says the send no longer waits when its hold is gone', async () => {
    open([held(3)], { [`POST /hub/v1/mail/send/holds/${HOLD}/cancel`]: { status: 404, body: { detail: 'Not found.', code: 'not_found' } } });
    const email = await emailRegion();
    await userEvent.click(within(email).getByRole('button', { name: 'Annuler l’envoi' }));
    expect(await within(email).findByRole('status')).toHaveTextContent('Cet envoi n’attend plus.');
  });

  it('offers no cancel once the time to cancel has passed', async () => {
    open([held(-2)]);
    const email = await emailRegion();
    expect(within(email).getByRole('status')).toHaveTextContent('Envoi en cours…');
    expect(within(email).queryByRole('button', { name: 'Annuler l’envoi' })).toBeNull();
  });

  it('shows the hub’s last word once the hold ends', async () => {
    open([{ ...mailItem(), status: 'done', note: 'Envoyé.' }]);
    const email = await emailRegion();
    expect(email).toHaveTextContent('Fait · Envoyé.');
    for (const name of ['Envoyer', 'Ne pas envoyer', 'Annuler l’envoi']) expect(within(email).queryByRole('button', { name })).toBeNull();
  });
});

describe('an email of a shape this app does not know', () => {
  it('is never approved, only declined, and stays out of Accept all', async () => {
    const odd: CardItem = { ...mailItem(), email: { from: 42, subject: 'x' } };
    const { calls } = open([odd, fileItem()], {
      'POST /hub/v1/chat/proposals/approve': outcome({}),
      'POST /hub/v1/chat/proposals/decline': outcome({ declined: [1] }),
    });
    const region = await screen.findByRole('region', { name: /2 actions attendent ton accord/ });
    expect(within(region).queryByRole('region')).toBeNull();
    expect(within(region).getAllByRole('checkbox')).toHaveLength(1);
    expect(within(region).getByText(odd.summary)).toBeInTheDocument();
    expect(within(region).getByText(/ne peut pas être envoyé d’ici/)).toBeInTheDocument();
    expect(within(region).queryByRole('button', { name: 'Envoyer' })).toBeNull();

    await userEvent.click(within(region).getByRole('button', { name: 'Tout accepter' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/hub/v1/chat/proposals/approve')).toBe(true));
    expect(calls.find((c) => c.path === '/hub/v1/chat/proposals/approve')!.body).toEqual({
      thread: 'lineup',
      items: [{ number: 2, rev: fileItem().rev }],
    });
    await userEvent.click(within(region).getByRole('button', { name: 'Ne pas envoyer' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/hub/v1/chat/proposals/decline')).toBe(true));
    expect(calls.find((c) => c.path === '/hub/v1/chat/proposals/decline')!.body).toEqual({
      thread: 'lineup',
      items: [{ number: 1, rev: odd.rev }],
    });
  });

  it('reads only what it can trust', () => {
    const email = (mailItem().email ?? {}) as Record<string, unknown>;
    expect(emailOf({ email: undefined })).toBeNull();
    expect(emailOf({ email: 'text' })).toBeNull();
    expect(emailOf({ email: [] })).toBeNull();
    expect(emailOf({ email: { ...email, to: 'max@example.com' } })).toBeNull();
    expect(emailOf({ email: { ...email, to: [], cc: [], bcc: [] } })).toBeNull();
    expect(emailOf({ email: { ...email, preview: null } })).toBeNull();
    // Without its digest, or with a file it can't read, it can't be shown whole: no card.
    expect(emailOf({ email: { ...email, digest: undefined } })).toBeNull();
    expect(emailOf({ email: { ...email, digest: 'abc' } })).toBeNull();
    expect(emailOf({ email: { ...email, attachments: [{ size: 3 }, { name: 'a.txt' }] } })).toBeNull();
    expect(emailOf({ email: { ...email, attachments: 'a.txt' } })).toBeNull();
    // Every field the digest covers, missing or of another shape: shown empty it would be
    // approved unseen, so there is no card (a malformed cc must not read as no cc).
    for (const key of ['account', 'from', 'to', 'cc', 'bcc', 'subject', 'preview', 'attachments', 'digest']) {
      for (const value of [undefined, null, 7]) expect(emailOf({ email: { ...email, [key]: value } }), `${key}: ${value}`).toBeNull();
    }
    expect(emailOf({ email: { ...email, cc: ['kim@example.com', 4] } })).toBeNull();
    expect(emailOf({ email: { ...email, cc: 'kim@example.com' } })).toBeNull();
    for (const file of [{ name: 'a.txt' }, { name: 'a.txt', type: 'text/plain' }, { name: 'a.txt', type: 'text/plain', size: -1 }, { name: 'a.txt', type: 7, size: 3 }]) {
      expect(emailOf({ email: { ...email, attachments: [file] } }), JSON.stringify(file)).toBeNull();
    }
    for (const recipients of ['4', 0, 2.5, null]) expect(emailOf({ email: { ...email, recipients } }), `${recipients}`).toBeNull();
    // Only the count may be missing, and an unknown key is ignored.
    expect(emailOf({ email })!.recipients).toBe(4);
    expect(emailOf({ email: { ...email, recipients: undefined, later: 1 } })).toMatchObject({ recipients: null, cc: email.cc });
    expect(emailOf({ email: { ...email, attachments: [] } })!.attachments).toEqual([]);
  });

  it('names a file’s kind from its type', () => {
    expect(fileKind('application/pdf')).toBe('PDF');
    expect(fileKind('image/jpeg')).toBe('JPEG');
    expect(fileKind('image/svg+xml')).toBe('SVG');
    expect(fileKind('text/plain; charset=utf-8')).toBe('TXT');
    expect(fileKind('application/vnd.openxmlformats-officedocument.wordprocessingml.document')).toBe('DOCX');
    expect(fileKind('application/vnd.some-vendor.thing')).toBe('application/vnd.some-vendor.thing');
    expect(fileKind('pdf')).toBe('pdf');
  });
});
