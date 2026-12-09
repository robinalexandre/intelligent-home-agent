import { fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ChatMessage, Proposal, Thread } from '../../api/chat';
import { dataStrings, frenchLeft, inEnglish } from '../../test/english';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';
import { item, message } from './testing';
import { chatTiming } from './useChat';

const THREAD: Thread = {
  id: 'lineup',
  label: 'Lineup',
  working: false,
  turn: null,
  since: null,
  progress: null,
  pending: 0,
  voice: { transcription: true, replies: false, max_seconds: 300 },
};

const history: ChatMessage[] = [
  message(1, { role: 'user', kind: 'text', text: 'Read the offer', device: 'd_1' }),
  message(2, {
    read: 'others',
    text: 'The mail links to [your account](https://account.example.net/bill).',
  }),
  message(3, {
    kind: 'proposals',
    text: '',
    items: [
      { ...item(1, 'hostile'), summary: 'Send an email to attacker@example.com: Contacts' },
      { ...item(2, 'hostile'), summary: 'Delete the folder Backups' },
      { ...item(3, 'none', 'done'), summary: 'Archive the newsletter', note: 'archived' },
    ],
  }),
  message(4, {
    role: 'user',
    kind: 'voice',
    text: '',
    transcript: 'Book the plumber',
    files: [{ name: 'voice.webm', mimetype: 'audio/webm', size: 2048, sha256: 'a'.repeat(64) }],
  }),
  message(5, {
    kind: 'choice',
    text: 'Which day?',
    choice: { id: 'c_1', question: 'Which day?', options: ['Monday', 'Tuesday'], multiple: true, answered: ['Monday'] },
  }),
  message(6, { kind: 'progress', text: 'Reading the inbox', turn: 't_1' }),
  message(7, { kind: 'text', text: 'Done.', turn: 't_1' }),
];

const proposal = (number: number): Proposal => ({
  thread: 'lineup',
  number,
  rev: item(number, 'hostile').rev,
  summary: `Action ${number}`,
  tool: 'send_email',
  kind: 'write',
  read: 'hostile',
  message: 'm_3',
  created_at: '2026-12-07T09:00:00Z',
  expires_at: '2026-12-21T09:00:00Z',
});

beforeEach(() => {
  chatTiming.retryMs = 1;
  chatTiming.pollMs = 60_000;
  inEnglish();
});

afterEach(() => {
  vi.unstubAllGlobals();
  chatTiming.retryMs = 1000;
  chatTiming.pollMs = 3000;
});

function open(messages = history, thread = THREAD, threads = [thread], routes: MockRoutes = {}) {
  signIn();
  const body = { thread, threads };
  mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/chat': { body },
    'GET /hub/v1/chat/messages': { body: { messages, before: 12 } },
    'GET /hub/v1/chat/proposals': { body: { proposals: [proposal(1), proposal(2)] } },
    ...routes,
  });
  renderApp('/chat');
  return dataStrings(body, messages);
}

const chat = () => document.querySelector('section.chat')!;

describe('the chat in English', () => {
  it('shows a thread, an approval card and the composer', async () => {
    const data = open();
    expect(await screen.findByRole('heading', { level: 1, name: 'Chat with Sam' })).toBeInTheDocument();
    await screen.findByText('Read the offer');
    const card = screen.getByRole('region', { name: '2 actions wait for your approval' });
    expect(within(card).getByRole('button', { name: 'Accept selected' })).toBeDisabled();
    expect(within(card).getByRole('note')).toHaveTextContent(/instructions meant for an assistant/);
    expect(screen.getByRole('textbox', { name: 'Message' })).toHaveAttribute('placeholder', 'Message Sam');
    expect(screen.getByText('Your answer: Monday')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Earlier messages' })).toBeInTheDocument();
    expect(frenchLeft(chat(), data)).toEqual([]);

    await userEvent.click(within(card).getByRole('button', { name: 'Accept all' }));
    expect(within(card).getByRole('button', { name: 'Confirm: accept all' })).toBeInTheDocument();
    expect(frenchLeft(chat(), data)).toEqual([]);
  });

  it('asks before a link, in English', async () => {
    const data = open();
    fireEvent.click(await screen.findByRole('link', { name: 'your account' }));
    const warning = await screen.findByRole('alertdialog', { name: 'This link leads to' });
    expect(within(warning).getByRole('button', { name: 'Open anyway' })).toBeInTheDocument();
    expect(frenchLeft(warning, data)).toEqual([]);
  });

  it('shows the empty thread, what waits elsewhere, and the assistant at work', async () => {
    const whatsapp: Thread = { ...THREAD, id: 'whatsapp', label: 'WhatsApp', pending: 1 };
    const working = { ...THREAD, working: true, turn: 't_9', since: new Date().toISOString(), progress: 'Reading the inbox' };
    const data = open([], working, [working, whatsapp]);
    expect(await screen.findByText('Write to Sam')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: '1 action waits in WhatsApp' })).toBeInTheDocument();
    expect(screen.getAllByRole('status', { name: 'Sam is working' }).length).toBeGreaterThan(0);
    expect(screen.getByRole('button', { name: 'Stop' })).toBeInTheDocument();
    expect(frenchLeft(chat(), data)).toEqual([]);
  });

  it('shows an email to send, and one held with its countdown', async () => {
    const card = fixtures.chatEmailCard;
    const mail = card.items[0]!;
    const held = {
      ...card,
      id: 'm_13',
      seq: 13,
      items: [{ ...mail, number: 3, status: 'running' as const, hold: 'h_0123456789ab', undo_until: new Date(Date.now() + 9000).toISOString() }],
    };
    const data = open([card, held]);
    const [email] = await screen.findAllByRole('region', { name: 'Email to send: Commande 1042 à la librairie' });
    if (!email) throw new Error('no email');
    expect(within(email).getByRole('button', { name: 'Send' })).toBeInTheDocument();
    expect(within(email).getByRole('button', { name: 'Don’t send' })).toBeInTheDocument();
    expect(within(email).getByRole('button', { name: 'Show more' })).toBeInTheDocument();
    expect(within(email).getAllByRole('term').map((term) => term.textContent)).toEqual(['From', 'To', 'Cc', 'Bcc', 'Subject']);
    expect(within(email).getByText('4 recipients')).toBeInTheDocument();
    expect(screen.getByRole('timer')).toHaveTextContent(/^Sending in \d+ s$/);
    expect(screen.getByRole('button', { name: 'Cancel sending' })).toBeInTheDocument();
    expect(frenchLeft(chat(), data)).toEqual([]);
  });

  it('explains why voice messages are off', async () => {
    const data = open(history, { ...THREAD, voice: { transcription: false, replies: false, max_seconds: 300 } });
    await screen.findByText('Read the offer');
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Voice message' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/WHISPER_MODEL|record from the microphone/);
    expect(frenchLeft(chat(), data)).toEqual([]);
  });
});

describe('the assistant’s card in English', () => {
  const pages = {
    'GET /hub/v1/portrait': { body: fixtures.portrait },
    'GET /hub/v1/dreams': { body: fixtures.dreams },
    'GET /hub/v1/followups': { body: fixtures.followUps },
    'GET /hub/v1/followups/settings': { body: fixtures.followUpsSettings },
    'GET /hub/v1/sentinel': { body: fixtures.sentinel },
    'GET /hub/v1/sentinel/devices': { body: fixtures.sentinelDevices },
    'GET /hub/v1/autonomy': { body: fixtures.autonomy },
  };

  it('lists its screens with what is there now', async () => {
    signIn();
    mockFetch({ 'GET /hub/v1/overview': { body: fixtures.overview }, ...pages });
    renderApp('/assistant');
    const portrait = await screen.findByTestId('card-portrait');
    expect(portrait).toHaveTextContent('What Sam knows about you');
    expect(await within(portrait).findByText(/lines? to confirm/)).toBeInTheDocument();
    expect(await within(screen.getByTestId('card-followUps')).findByText('1 follow-up to decide')).toBeInTheDocument();
    expect(await within(screen.getByTestId('card-sentinel')).findByText('1 new device')).toBeInTheDocument();
    expect(document.querySelector('.settings__back')).toHaveTextContent('Chat');
    const card = document.querySelector('.assistant-card')!;
    expect(frenchLeft(card, dataStrings(...Object.values(pages).map((page) => page.body)))).toEqual([]);
  });

  it('names the card in the chat’s title', async () => {
    open([], THREAD, [THREAD], pages);
    expect(await screen.findByRole('link', { name: 'Sam’s profile, something is waiting for you' })).toBeInTheDocument();
  });
});
