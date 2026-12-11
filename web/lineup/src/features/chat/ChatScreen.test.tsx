import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ChatMessage, Proposal, Thread } from '../../api/chat';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type MockRoutes } from '../../test/renderApp';
import { item, message } from './testing';
import { codeTiming } from '../settings/PasswordFillDialog';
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

const hostileCard = message(3, {
  kind: 'proposals',
  text: '',
  items: [
    { ...item(1, 'hostile'), summary: 'Send an email to attacker@example.com: Contacts' },
    { ...item(2, 'hostile'), summary: 'Delete the folder Backups' },
  ],
});

const history: ChatMessage[] = [
  message(1, { role: 'user', kind: 'text', text: 'Read the offer', device: 'd_1' }),
  message(2, { text: 'The page asks for **two things**; they wait for your go.' }),
  hostileCard,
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
});

afterEach(() => {
  vi.unstubAllGlobals();
  chatTiming.retryMs = 1000;
  chatTiming.pollMs = 3000;
});

function open(routes: MockRoutes = {}, messages = history, thread = THREAD) {
  signIn();
  const calls = mockFetch({
    'GET /hub/v1/overview': { body: fixtures.overview },
    'GET /hub/v1/chat': { body: { thread, threads: [thread] } },
    'GET /hub/v1/chat/messages': { body: { messages, before: null } },
    'GET /hub/v1/chat/proposals': { body: { proposals: [proposal(1), proposal(2)] } },
    ...routes,
  });
  return { ...renderApp('/chat'), calls };
}

const card = () => screen.getByRole('region', { name: /2 actions attendent ton accord/ });

describe('Files pasted or dropped in the chat', () => {
  const capture = () => new File(['png'], 'capture.png', { type: 'image/png' });
  const pdf = () => new File(['pdf'], 'offer.pdf', { type: 'application/pdf' });
  const attached = () => within(screen.getByRole('list', { name: 'Joindre un fichier' })).getAllByRole('listitem');
  const field = () => screen.findByRole('textbox', { name: 'Message' });

  it('attaches what is pasted in the field and sends it as the picker does', async () => {
    const user = userEvent.setup();
    const sent = message(4, { role: 'user', text: '' });
    const { calls } = open({
      'POST /hub/v1/chat/messages': { status: 202, body: { message: sent, turn: { id: 't_1', started_at: sent.created_at } } },
    });
    const input = await field();
    expect(fireEvent.paste(input, { clipboardData: { files: [capture(), pdf()] } })).toBe(false);
    expect(attached().map((row) => row.textContent)).toEqual([
      expect.stringContaining('capture.png'),
      expect.stringContaining('offer.pdf'),
    ]);

    await user.click(screen.getByRole('button', { name: 'Envoyer' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({
      files: [
        { name: 'capture.png', mimetype: 'image/png', data: btoa('png') },
        { name: 'offer.pdf', mimetype: 'application/pdf', data: btoa('pdf') },
      ],
    });
  });

  it('attaches what is pasted while the field has not the focus', async () => {
    open();
    const input = await field();
    expect(fireEvent.paste(document.body, { clipboardData: { files: [capture()] } })).toBe(false);
    expect(attached()).toHaveLength(1);
    expect(input).toHaveFocus();
  });

  it('leaves pasted text to the browser', async () => {
    const user = userEvent.setup();
    open();
    const input = await field();
    expect(fireEvent.paste(document.body, { clipboardData: { files: [] } })).toBe(true);
    await user.click(input);
    await user.paste('Some words');
    expect(input).toHaveValue('Some words');
    expect(screen.queryByRole('list', { name: 'Joindre un fichier' })).not.toBeInTheDocument();
  });

  it('refuses pasted files over the limit', async () => {
    open();
    const files = Array.from({ length: 5 }, capture);
    fireEvent.paste(await field(), { clipboardData: { files } });
    expect(screen.getByRole('alert')).toHaveTextContent('Quatre fichiers au plus par message.');
    expect(screen.queryByRole('list', { name: 'Joindre un fichier' })).not.toBeInTheDocument();
  });

  it('attaches files dropped on the thread', async () => {
    open();
    await field();
    fireEvent.drop(screen.getByRole('log'), { dataTransfer: { files: [pdf()], types: ['Files'] } });
    expect(attached()[0]).toHaveTextContent('offer.pdf');
  });
});

describe('The jump to the newest message', () => {
  const jump = () => screen.queryByRole('button', { name: 'Aller au dernier message' });

  it('counts only what arrives while the reader is up, and nothing once the end is back', async () => {
    chatTiming.pollMs = 20;
    let messages = [message(1), message(2)];
    open({ 'GET /hub/v1/chat/messages': () => ({ body: { messages, before: null } }) }, messages);
    await screen.findByText('text 2');
    const log = screen.getByRole('log');
    const scrollTo = vi.fn();
    Object.defineProperties(log, {
      scrollHeight: { value: 2000 },
      clientHeight: { value: 500 },
      scrollTo: { value: scrollTo },
    });

    messages = [...messages, message(3)];
    await screen.findByText('text 3');
    expect(jump()).not.toBeInTheDocument();

    log.scrollTop = 100;
    fireEvent.scroll(log);
    expect(jump()).toBeInTheDocument();
    expect(jump()).toHaveTextContent('');

    messages = [
      ...messages,
      ...[4, 5, 6].map((seq) => message(seq, { kind: 'progress', turn: 't_1' })),
      message(7, { role: 'user' }),
      message(8),
    ];
    await screen.findByText('text 8');
    expect(jump()).toHaveTextContent(/^1$/);

    fireEvent.click(jump()!);
    expect(scrollTo).toHaveBeenCalled();
    expect(jump()).toHaveTextContent('');

    log.scrollTop = 1500;
    fireEvent.scroll(log);
    expect(jump()).not.toBeInTheDocument();
  });
});

describe('Links in the chat', () => {
  const thread = [
    message(1, { role: 'user', kind: 'text', text: 'Regarde example.org', device: 'd_1', read: 'none' }),
    message(2, {
      read: 'others',
      text: 'Le mail renvoie vers [ton espace client](https://espace-client.example.net/facture), et voici [le site](https://example.org/a).',
    }),
  ];

  it('asks first for a site never seen after reading others’ content, naming the real site', async () => {
    const opened = vi.fn();
    vi.stubGlobal('open', opened);
    open({}, thread);
    const suspicious = await screen.findByRole('link', { name: 'ton espace client' });
    fireEvent.click(suspicious);
    const warning = await screen.findByRole('alertdialog', { name: 'Ce lien mène à' });
    expect(within(warning).getByText('espace-client.example.net')).toBeInTheDocument();
    expect(warning).toHaveTextContent(/jamais ouvert ce site/);
    fireEvent.click(within(warning).getByRole('button', { name: 'Annuler' }));
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(opened).not.toHaveBeenCalled();

    fireEvent.click(suspicious);
    fireEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Ouvrir quand même' }));
    expect(opened).toHaveBeenCalledWith('https://espace-client.example.net/facture', '_blank', 'noopener,noreferrer');
    // Opened once, the site is known in this thread.
    fireEvent.click(suspicious);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('never offers pairing from the chat, and asks before an in-app action after a read', async () => {
    open({}, [
      message(1, {
        read: 'others',
        text: '[Appairer](hub://pair?host=agent.example.net&code=ABCDE12345) ou [photo du repas](hub://meals?new=photo)',
      }),
    ]);
    const action = await screen.findByRole('link', { name: 'photo du repas' });
    expect(screen.queryByRole('link', { name: 'Appairer' })).not.toBeInTheDocument();
    expect(screen.getByText('Appairer')).toBeInTheDocument();
    fireEvent.click(action);
    const warning = await screen.findByRole('alertdialog', { name: 'Ce lien mène à' });
    expect(within(warning).getByText('hub://meals')).toBeInTheDocument();
  });

  it('fills the login the assistant asked for over the chat, then says so in the chat', async () => {
    const login = [
      message(1, {
        read: 'others',
        text: 'Touche le bouton ci-dessous.\n\n🔑 [Remplir ma connexion sur impots.example depuis mes mots de passe](hub://fill)',
      }),
    ];
    const sent = message(2, { role: 'user', text: 'ok', device: 'd_1' });
    const { calls } = open(
      {
        'GET /hub/v1/browser/login-field': {
          body: { field: 'username', origin: 'https://www.impots.example', site: 'impots.example', in_frame: false, vaults: [] },
        },
        'POST /hub/v1/browser/fill': { body: { status: 'filled', filled: ['username', 'password'] } },
        'POST /hub/v1/chat/messages': {
          status: 202,
          body: { message: sent, turn: { id: 't_1', status: 'queued', message: 'm_2', reply: null } },
        },
      },
      login,
    );
    fireEvent.click(await screen.findByRole('link', { name: /Remplir ma connexion sur impots\.example/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Remplir depuis mes mots de passe' });
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(within(dialog).getByText('Tu te connectes à impots.example')).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText('Identifiant'), 'sam@example.com');
    await userEvent.type(within(dialog).getByLabelText('Mot de passe'), 'fake-password');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remplir' }));

    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/hub/v1/chat/messages')).toBe(true));
    expect(calls.find((c) => c.path === '/hub/v1/browser/login-field?from=chat')).toBeDefined();
    expect(calls.find((c) => c.path === '/hub/v1/browser/fill')!.body).toEqual({
      origin: 'https://www.impots.example',
      username: 'sam@example.com',
      password: 'fake-password',
      from: 'chat',
      submit: true,
    });
    expect(calls.find((c) => c.path === '/hub/v1/chat/messages')!.body).toEqual({
      text: 'C’est fait : ma connexion sur impots.example est remplie et envoyée.',
    });
    expect(screen.queryByRole('dialog', { name: 'Remplir depuis mes mots de passe' })).not.toBeInTheDocument();
  });

  it('asks the code the site wants after the password, types it, and says so when cancelled', async () => {
    Object.assign(codeTiming, { pollMs: 5, polls: 8, afterSendMs: 5 });
    const login = [message(1, { read: 'others', text: '🔑 [Remplir ma connexion sur impots.example](hub://fill)' })];
    const sent = message(2, { role: 'user', text: 'ok', device: 'd_1' });
    let reads = 0;
    let codeStill = true;
    const { calls } = open(
      {
        'GET /hub/v1/browser/login-field': () => {
          reads += 1;
          const code = reads >= 3 && codeStill;
          return {
            body: { field: reads === 1 ? 'username' : null, code, origin: 'https://auth.impots.example', site: 'impots.example', in_frame: false, vaults: [] },
          };
        },
        'POST /hub/v1/browser/fill': { body: { status: 'filled', filled: ['username', 'password'], code_step: true } },
        'POST /hub/v1/chat/messages': {
          status: 202,
          body: { message: sent, turn: { id: 't_1', status: 'queued', message: 'm_2', reply: null } },
        },
      },
      login,
    );
    fireEvent.click(await screen.findByRole('link', { name: /Remplir ma connexion sur impots\.example/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Remplir depuis mes mots de passe' });
    await userEvent.type(within(dialog).getByLabelText('Mot de passe'), 'fake-password');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remplir' }));

    const step = await screen.findByRole('dialog', { name: 'Saisir le code' });
    expect(calls.some((c) => c.path === '/hub/v1/browser/login-field?from=chat&expect=code')).toBe(true);
    expect(within(step).getByTestId('fill-site')).toHaveTextContent('impots.example');
    expect(within(step).getByText(/https:\/\/auth\.impots\.example/)).toBeInTheDocument();
    const input = within(step).getByLabelText('Code');
    expect(input).toHaveAttribute('autocomplete', 'one-time-code');
    expect(input).toHaveAttribute('inputmode', 'numeric');
    await userEvent.type(input, '482915');
    await userEvent.click(within(step).getByRole('button', { name: 'Envoyer le code' }));
    expect(await within(step).findByText('Le site demande encore un code : vérifie-le et réessaie.')).toBeInTheDocument();
    expect(input).toHaveValue('');
    const posts = calls.filter((c) => c.path === '/hub/v1/browser/fill');
    expect(posts[1]?.body).toEqual({ origin: 'https://auth.impots.example', code: '482915', submit: true, from: 'chat' });

    await userEvent.click(within(step).getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/hub/v1/chat/messages')).toBeDefined());
    expect(calls.find((c) => c.path === '/hub/v1/chat/messages')!.body).toEqual({
      text: 'Ma connexion sur impots.example est remplie, et le site attend un code.',
    });

    // Opened again straight on the code, and taken this time: the login is done.
    codeStill = true;
    await userEvent.click(screen.getByRole('link', { name: /Remplir ma connexion sur impots\.example/ }));
    const again = await screen.findByRole('dialog', { name: 'Saisir le code' });
    await userEvent.type(within(again).getByLabelText('Code'), '482915');
    codeStill = false;
    await userEvent.click(within(again).getByRole('button', { name: 'Envoyer le code' }));
    await waitFor(() => expect(calls.filter((c) => c.path === '/hub/v1/chat/messages')).toHaveLength(2));
    const last = calls.filter((c) => c.path === '/hub/v1/chat/messages')[1]!.body as { text: string };
    expect(last.text).not.toContain('Seul');
    expect(last.text).not.toContain('attend un code');
  });

  it('opens a site the user sent without asking', async () => {
    open({}, thread);
    const known = await screen.findByRole('link', { name: 'le site' });
    expect(known).toHaveAttribute('href', 'https://example.org/a');
    fireEvent.click(known);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });
});

describe('Discussion', () => {
  it('shows the thread, the markdown, and the card that warns after a hostile read', async () => {
    open();
    expect(await screen.findByRole('heading', { level: 1, name: 'Discussion avec Sam' })).toBeInTheDocument();
    expect(await screen.findByText('Read the offer')).toBeInTheDocument();
    expect(screen.getByText('two things').tagName).toBe('STRONG');
    const region = card();
    expect(within(region).getByRole('note')).toHaveTextContent(/instructions adressées à un assistant/);
    // Nothing is ticked after a hostile read: each line is the user's own choice.
    const boxes = within(region).getAllByRole('checkbox');
    expect(boxes.map((b) => (b as HTMLInputElement).checked)).toEqual([false, false]);
    expect(within(region).getByRole('checkbox', { name: /attacker@example.com/ })).toBeInTheDocument();
    expect(within(region).getByRole('button', { name: 'Accepter la sélection' })).toBeDisabled();
    expect(screen.getByRole('link', { name: /Discussion/ })).toHaveAttribute('aria-current', 'page');
  });

  it('approves only the ticked action, by number and rev', async () => {
    const { calls } = open({
      'POST /hub/v1/chat/proposals/approve': {
        body: {
          outcome: {
            thread: 'lineup',
            done: [{ number: 1, summary: 'Send', note: null }],
            failed: [],
            declined: [],
            message: message(4, { kind: 'result', text: '✅ Sent.', reply_to: 'm_3' }),
          },
        },
      },
    });
    await screen.findByText('Read the offer');
    const region = card();
    await userEvent.click(within(region).getByRole('checkbox', { name: /attacker@example.com/ }));
    await userEvent.click(within(region).getByRole('button', { name: 'Accepter la sélection (1)' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/hub/v1/chat/proposals/approve')).toBe(true));
    const sent = calls.find((c) => c.path === '/hub/v1/chat/proposals/approve')!;
    expect(sent.body).toEqual({ thread: 'lineup', items: [{ number: 1, rev: hostileCard.items[0]!.rev }] });
    expect(sent.headers.get('Idempotency-Key')).toBeTruthy();
    expect(await screen.findByText('✅ Sent.')).toBeInTheDocument();
  });

  it('asks a second click to approve everything after a hostile read', async () => {
    const { calls } = open();
    await screen.findByText('Read the offer');
    const region = card();
    await userEvent.click(within(region).getByRole('button', { name: 'Tout accepter' }));
    expect(calls.some((c) => c.path.endsWith('/approve'))).toBe(false);
    expect(within(region).getByRole('button', { name: 'Confirmer : tout accepter' })).toBeInTheDocument();
  });

  it('says so when the actions changed, and runs nothing', async () => {
    open({
      'POST /hub/v1/chat/proposals/approve': {
        status: 409,
        body: { code: 'proposal_changed', detail: 'Changed.', current: [] },
      },
    });
    await screen.findByText('Read the offer');
    const region = card();
    await userEvent.click(within(region).getByRole('checkbox', { name: /Backups/ }));
    fireEvent.keyDown(within(region).getByRole('checkbox', { name: /Backups/ }), { key: 'Enter', ctrlKey: true });
    expect(await within(region).findByRole('alert')).toHaveTextContent(/ont changé depuis/);
  });

  it('declines the selection', async () => {
    const { calls } = open({
      'POST /hub/v1/chat/proposals/decline': {
        body: { outcome: { thread: 'lineup', done: [], failed: [], declined: [2], message: null } },
      },
    });
    await screen.findByText('Read the offer');
    const region = card();
    await userEvent.click(within(region).getByRole('checkbox', { name: /Backups/ }));
    await userEvent.click(within(region).getByRole('button', { name: 'Refuser la sélection' }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith('/decline'))).toBe(true));
    expect(calls.find((c) => c.path.endsWith('/decline'))!.body).toEqual({
      thread: 'lineup',
      items: [{ number: 2, rev: hostileCard.items[1]!.rev }],
    });
  });

  it('sends with Entrée, keeps Maj + Entrée for a new line, and shows the message', async () => {
    const sent = message(5, { role: 'user', text: 'Hello\nthere', device: 'd_1' });
    const { calls } = open({
      'POST /hub/v1/chat/messages': {
        status: 202,
        body: { message: sent, turn: { id: 't_1', status: 'queued', message: 'm_5', reply: null } },
      },
    });
    await screen.findByText('Read the offer');
    const input = screen.getByRole('textbox', { name: 'Message' });
    await userEvent.type(input, 'Hello{Shift>}{Enter}{/Shift}there{Enter}');
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/hub/v1/chat/messages')).toBe(true));
    expect(calls.find((c) => c.method === 'POST' && c.path === '/hub/v1/chat/messages')!.body).toEqual({
      text: 'Hello\nthere',
    });
    expect(await screen.findByText(/Hello/)).toBeInTheDocument();
    expect(input).toHaveValue('');
    expect(screen.getByRole('status', { name: 'Sam travaille' })).toBeInTheDocument();
  });

  it('replies to any message: a quote bar over the composer, reply_to sent, the quote shown', async () => {
    const sent = message(5, { role: 'user', text: 'Which two?', device: 'd_1', reply_to: 'm_2' });
    const { calls } = open({
      'POST /hub/v1/chat/messages': {
        status: 202,
        body: { message: sent, turn: { id: 't_1', status: 'queued', message: 'm_5', reply: null } },
      },
    });
    await screen.findByText('Read the offer');
    const buttons = screen.getAllByRole('button', { name: 'Répondre' });
    await userEvent.click(buttons[1]!);
    expect(screen.getByText('Réponse à Sam')).toBeInTheDocument();
    await userEvent.type(screen.getByRole('textbox', { name: 'Message' }), 'Which two?{Enter}');
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/hub/v1/chat/messages')).toBe(true));
    expect(calls.find((c) => c.method === 'POST' && c.path === '/hub/v1/chat/messages')!.body).toEqual({
      text: 'Which two?',
      reply_to: 'm_2',
    });
    expect(await screen.findByText('Which two?', { selector: 'p' })).toBeInTheDocument();
    expect(screen.queryByText('Réponse à Sam')).not.toBeInTheDocument();
    expect(document.querySelectorAll('.chat-quote').length).toBe(1);
  });

  it('shows what the assistant does while it works, and stops it', async () => {
    const working = { ...THREAD, working: true, turn: 't_9', since: new Date().toISOString(), progress: 'Reading the inbox' };
    const { calls } = open(
      { 'POST /hub/v1/chat/turns/t_9/cancel': { body: { turn: { id: 't_9', status: 'cancelled' } } } },
      [message(1, { role: 'user', text: 'Sort my mail' }), message(2, { kind: 'progress', text: 'Reading the inbox', turn: 't_9' })],
      working,
    );
    expect(await screen.findByText(/Reading the inbox/, { selector: 'li' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Arrêter' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/hub/v1/chat/turns/t_9/cancel')).toBe(true));
  });

  it('explains why voice messages are off on this hub', async () => {
    open({}, history, { ...THREAD, voice: { transcription: false, replies: false, max_seconds: 300 } });
    await screen.findByText('Read the offer');
    const mic = screen.getByRole('button', { name: 'Message vocal' });
    expect(mic).toHaveAttribute('aria-disabled', 'true');
    fireEvent.pointerDown(mic);
    expect(await screen.findByRole('alert')).toHaveTextContent(/WHISPER_MODEL|enregistrer le micro/);
  });

  it('shows a voice message with its transcript, and a choice to tap', async () => {
    const choice = message(7, {
      kind: 'choice',
      text: 'Which day?',
      choice: { id: 'c_1', question: 'Which day?', options: ['Monday', 'Tuesday'], multiple: false, answered: null },
    });
    const { calls } = open(
      { 'POST /hub/v1/chat/choices/c_1': { status: 202, body: { turn: { id: 't_2', status: 'queued' } } } },
      [
        message(6, {
          role: 'user',
          kind: 'voice',
          text: '',
          transcript: 'Book the plumber',
          files: [{ name: 'voice.webm', mimetype: 'audio/webm', size: 2048, sha256: 'a'.repeat(64) }],
        }),
        choice,
      ],
    );
    expect(await screen.findByText('Book the plumber')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Écouter' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Monday' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/hub/v1/chat/choices/c_1')?.body).toEqual({ selected: ['Monday'] }));
  });

  it('shows a question asked in WhatsApp as buttons to tap, saying where the reply comes', async () => {
    const choice = message(7, {
      kind: 'choice',
      text: 'Tuesday or Thursday?',
      choice: {
        id: 'c_9',
        question: 'Tuesday or Thursday?',
        options: ['Tuesday', 'Thursday'],
        multiple: false,
        answered: null,
        thread: 'whatsapp',
      },
    });
    const { calls } = open({ 'POST /hub/v1/chat/choices/c_9': { status: 202, body: { turn: { id: 't_3', status: 'queued' } } } }, [
      choice,
    ]);
    expect(await screen.findByText(/Demandé aussi dans WhatsApp.: la réponse arrive là-bas/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Thursday' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/hub/v1/chat/choices/c_9')?.body).toEqual({ selected: ['Thursday'] }));
  });

  it('lists what waits in WhatsApp only when opened, and says where the result goes', async () => {
    const whatsapp: Thread = { id: 'whatsapp', label: 'WhatsApp', working: false, turn: null, since: null, progress: null, pending: 1 };
    signIn();
    const calls = mockFetch({
      'GET /hub/v1/overview': { body: fixtures.overview },
      'GET /hub/v1/chat': { body: { thread: THREAD, threads: [THREAD, whatsapp] } },
      'GET /hub/v1/chat/messages': { body: { messages: [], before: null } },
      'GET /hub/v1/chat/proposals': (_init, url) => ({
        body: {
          proposals:
            url.searchParams.get('thread') === 'whatsapp'
              ? [{ ...proposal(4), thread: 'whatsapp', read: 'others', summary: 'Email Jo' }]
              : [],
        },
      }),
    });
    renderApp('/chat');
    const toggle = await screen.findByRole('button', { name: '1 action attend dans WhatsApp' });
    expect(screen.queryByText('Email Jo')).not.toBeInTheDocument();
    await userEvent.click(toggle);
    expect(await screen.findByText('Email Jo')).toBeInTheDocument();
    expect(screen.getByText(/envoyé dans WhatsApp/)).toBeInTheDocument();
    expect(calls.some((c) => c.path === '/hub/v1/chat/proposals?thread=whatsapp')).toBe(true);
    expect(screen.getByText(/Écris à Sam/)).toBeInTheDocument();
  });
});
