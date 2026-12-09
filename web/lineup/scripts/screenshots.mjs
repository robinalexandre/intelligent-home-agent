// Screenshots of the built app against a mock hub: `npm run build && npm run screenshots`.
//
// Serves dist/ with `vite preview`, answers /hub/v1 from the hub's own fixtures
// (src/test/responses), pins the clock to the fixtures' day in
// Paris, and writes screenshots/<screen>-<light|dark>-<width>.png.
//
// Needs a Chromium for Playwright (`npx playwright install chromium`); without one it uses
// the installed Google Chrome (LINEUP_BROWSER_CHANNEL=chrome) or the browser at
// LINEUP_CHROMIUM.

import { mkdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { preview } from 'vite';
import { CHAT_SCREENS, chatApi } from './screens-chat.mjs';
import { PERSO_SCREENS, persoApi } from './screens-perso.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..');
const fixtures = join(root, 'src', 'test', 'responses');
const out = join(root, 'screenshots');
const fixture = (name) => readFileSync(join(fixtures, `${name}.json`), 'utf8');

// 15:35 in Paris, five minutes after the fixtures were generated.
const NOW = new Date('2026-11-26T14:35:00Z');
const SIZES = [
  [1280, 800],
  [420, 800],
];
// `LINEUP_SCHEMES=light` takes one scheme only.
const SCHEMES = process.env.LINEUP_SCHEMES?.split(',').filter(Boolean) ?? ['light', 'dark'];
// `LINEUP_LANG=en` (or es, zh) draws the app in that language (the device's choice in Réglages)
// and names the files `<screen>-en-…`. Screens that press a button by its French name are French only.
const LOCALES = { fr: 'fr-FR', en: 'en-GB', es: 'es-ES', zh: 'zh-CN' };
const LANG = Object.hasOwn(LOCALES, process.env.LINEUP_LANG ?? '') ? process.env.LINEUP_LANG : 'fr';

const pair = JSON.parse(fixture('device-pair'));
const session = { token: pair.token, device: { ...pair.device, name: 'PC', platform: 'windows', machine: 'windows' } };

const SESSION = '3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f';

const API = {
  'GET /hub/v1/overview': () => fixture(process.env.LINEUP_OVERVIEW ?? 'overview'),
  'GET /hub/v1/about': () => fixture('about'),
  'GET /hub/v1/devices/me': () => JSON.stringify({ device: session.device }),
  'POST /hub/v1/refresh': () => fixture('refresh'),
  // Sessions and Recherche (Rappels and Handoffs below)
  'GET /hub/v1/sessions': () => fixture('sessions'),
  'GET /hub/v1/sessions/facets': () => fixture('sessions-facets'),
  'GET /hub/v1/sessions/search': () => fixture('sessions-search'),
  [`GET /hub/v1/sessions/${SESSION}`]: () => fixture('session'),
  [`GET /hub/v1/sessions/${SESSION}/messages`]: (url) =>
    fixture(url.searchParams.get('stream') ? 'session-messages-agent' : 'session-messages'),
  'POST /hub/v1/handoffs/draft': () => fixture('handoff-draft'),
  'GET /hub/v1/dev': () => fixture('dev'),
  // « Tout marquer lu »: what it read (the overview stays the fixture's).
  'POST /hub/v1/dev/news/read': () => JSON.stringify({ prs: [], issues: [], builds: [] }),
  'GET /hub/v1/reminders': () => fixture('reminders'),
  'GET /hub/v1/handoffs': () => fixture('handoffs'),
  'GET /hub/v1/tasks': () => fixture('tasks'),
  'GET /hub/v1/guides': () => fixture('guides'),
  'GET /hub/v1/kb/graph': () => fixture('kb-graph'),
  'GET /hub/v1/meals': () => fixture('meals'),
  'GET /hub/v1/activity': () => fixture('activity'),
  'GET /hub/v1/kb/notes/acme-deploy-window': () => fixture('kb-note'),
  // Réglages › Discussion principale, then Réglages › <assistant>
  'GET /hub/v1/main-channels': () => fixture('main-channels'),
  'GET /hub/v1/followups': () => fixture('followups'),
  'GET /hub/v1/followups/settings': () => fixture('followups-settings'),
  'GET /hub/v1/sentinel': () => fixture('sentinel'),
  'GET /hub/v1/sentinel/devices': () => fixture('sentinel-devices'),
  'GET /hub/v1/autonomy': () => fixture('autonomy'),
  'GET /hub/v1/mail/send/accounts': () => fixture('mail-send-accounts'),
  'GET /hub/v1/mail/send/activity': () => fixture('mail-send-activity'),
  // Portrait and Rêves
  'GET /hub/v1/portrait': () => fixture('portrait'),
  'GET /hub/v1/dreams': () => fixture('dreams'),
  // Lieux (never the position history: the web does not show it)
  'GET /hub/v1/location/zones': () => fixture('location-zones'),
  'GET /hub/v1/location/tasks': () => fixture('location-tasks'),
  'GET /hub/v1/location/settings': () => fixture('location-history-settings'),
  ...persoApi(fixture),
};

// Portrait after months of use: twelve facts kept and eight guesses checked, so its lists end in
// "Tout voir".
function longPortrait() {
  const answer = JSON.parse(fixture('portrait'));
  const more = [
    'Court le mardi et le jeudi soir',
    'Ne mange pas de noix de cajou',
    'Prend le train plutôt que la voiture pour Lyon',
    'Fait ses comptes le premier du mois',
    'Arrose le potager le soir',
    'Appelle Jo le dimanche',
    'Préfère les réunions le matin',
    'Lit avant de dormir',
    'Range le garage en ce moment',
  ];
  answer.memory.facts.push(
    ...more.map((text, n) => ({ id: `f_${String(n).padStart(12, 'a')}`, text, since: `2026-11-${String(n + 10)}`, until: null })),
  );
  for (let n = 0; n < 5; n += 1) answer.guesses.recent.push({ ...answer.guesses.recent[n % answer.guesses.recent.length], day: '2026-11-22' });
  return JSON.stringify(answer);
}
const LONG_PORTRAIT = { 'GET /hub/v1/portrait': longPortrait };

// Portrait and Rêves, wide and at an iPhone's width (390 × 844); `-end` scrolled to the bottom.
const NIGHT_SCREENS = [
  { name: 'portrait', path: '/lineup/portrait' },
  { name: 'portrait-end', path: '/lineup/portrait', scrollToEnd: true },
  { name: 'portrait-long', path: '/lineup/portrait', api: LONG_PORTRAIT },
  { name: 'portrait-long-end', path: '/lineup/portrait', scrollToEnd: true, api: LONG_PORTRAIT },
  { name: 'portrait-facts', path: '/lineup/portrait/facts', api: LONG_PORTRAIT },
  { name: 'dreams', path: '/lineup/dreams' },
  { name: 'dreams-end', path: '/lineup/dreams', scrollToEnd: true },
];

// Lieux, wide and at an iPhone's width: the list, its end, a task's form and a new place's.
const PLACES_SCREENS = [
  { name: 'places', path: '/lineup/places' },
  { name: 'places-end', path: '/lineup/places', scrollToEnd: true },
  { name: 'places-task', path: '/lineup/places', act: (page) => page.getByRole('button', { name: /Vent au spot/ }).first().click() },
  { name: 'places-new', path: '/lineup/places', click: 'Ajouter un lieu' },
];

// Réglages and the assistant's screens.
const ASSISTANT_SCREENS = [
  { name: 'assistant-card', path: '/lineup/assistant' },
  { name: 'assistant-settings', path: '/lineup/settings' },
  { name: 'assistant-settings-end', path: '/lineup/settings', scrollToEnd: true },
  { name: 'assistant-followups', path: '/lineup/settings/followups' },
  { name: 'assistant-sentinel', path: '/lineup/settings/sentinel' },
  { name: 'assistant-approvals', path: '/lineup/settings/approvals' },
  { name: 'assistant-mail-send', path: '/lineup/settings/mail-send' },
];

// Réglages › Fonctionnalités: a hub with notes and push (what is still to connect on top), its
// end, and a hub that serves its features without letting the app switch them.
// The hub answers these in the language asked (`?lang=`).
const FEATURES_API = {
  'GET /hub/v1/features': () => fixture(LANG === 'en' ? 'features-en' : 'features'),
  'GET /hub/v1/to-connect': () => fixture(LANG === 'en' ? 'to-connect-en' : 'to-connect'),
};
// The groups start folded; `features-open` has two opened on this device, `features-search` a
// search typed without its accents.
const openGroups = () => window.localStorage.setItem('lineup.features.open-groups.v1', JSON.stringify(['talk', 'money']));
const openHome = () => window.localStorage.setItem('lineup.features.open-groups.v1', JSON.stringify(['home_car']));
const CONFIGURE_API = {
  ...FEATURES_API,
  'GET /hub/v1/features/home_assistant/settings': () => fixture('feature-settings-home-assistant'),
  'GET /hub/v1/features/telegram/settings': () => fixture('feature-settings-telegram'),
  'PUT /hub/v1/features/home_assistant/settings': () => ({
    status: 422,
    body: JSON.stringify({ detail: 'L’adresse a changé : saisis à nouveau la clé pour la nouvelle.', code: 'invalid', field: 'HA_TOKEN' }),
  }),
};
// "Add to the server" (§2.9): root's supervisor adds the knowledge base; its confirmation, then
// its progress under the row while the image downloads.
const openLearns = () => window.localStorage.setItem('lineup.features.open-groups.v1', JSON.stringify(['learns']));
function featuresWithAdd() {
  const answer = JSON.parse(fixture('features'));
  const kb = answer.features.find((feature) => feature.name === 'kb');
  kb.server_add = {
    kind: 'brick',
    name: 'kb',
    label: 'la base de connaissances',
    download_mb: 900,
    confirm:
      'Cela ajoute la base de connaissances à ton serveur : environ 900 Mo à télécharger, puis le serveur redémarre (quelques minutes). S’il ne répond pas ensuite, tout revient comme avant.',
  };
  return JSON.stringify(answer);
}
const serverJob = (state, label) => ({
  id: 'a1b2c3d4e5f60718',
  kind: 'brick',
  name: 'kb',
  label: 'la base de connaissances',
  on: true,
  state,
  state_label: label,
  final: false,
  reason: null,
  reason_text: null,
  steps: ['preparing', state],
  started_at: '2026-11-26T14:34:00Z',
  at: '2026-11-26T14:35:00Z',
});
// No job until the page asks for one (each page starts with the list).
let serverAsked = false;
const SERVER_ADD_API = {
  ...FEATURES_API,
  'GET /hub/v1/features': () => {
    serverAsked = false;
    return featuresWithAdd();
  },
  'GET /hub/v1/server/bricks': () =>
    JSON.stringify({
      mode: 'supervisor',
      available: true,
      items: [],
      job: serverAsked ? serverJob('pulling', 'Téléchargement') : null,
      busy: serverAsked,
      manual: null,
    }),
  'POST /hub/v1/server/bricks': () => {
    serverAsked = true;
    return { status: 202, body: JSON.stringify({ job: serverJob('preparing', 'Préparation') }) };
  },
};
const SERVER_ADD_SCREENS = [
  {
    name: 'features-server-add',
    path: '/lineup/settings/features',
    api: SERVER_ADD_API,
    init: openLearns,
    act: (page) => page.getByRole('button', { name: /Ajouter au serveur/ }).first().click(),
  },
  {
    name: 'features-server-progress',
    path: '/lineup/settings/features',
    api: SERVER_ADD_API,
    init: openLearns,
    settleMs: 2500,
    act: async (page) => {
      await page.getByRole('button', { name: /Ajouter au serveur/ }).first().click();
      await page.getByRole('alertdialog').getByRole('button', { name: 'Ajouter' }).click();
      await page.getByTestId('server-job').scrollIntoViewIfNeeded();
    },
  },
];
// A connector signed in from the app (§2.10), and the computers asked to run the hub's signed
// handoffs (§6.2), both from a hub of API level 7 with signing on.
const LEVEL_7_API = {
  ...FEATURES_API,
  'GET /hub/v1/about': () => JSON.stringify({ ...JSON.parse(fixture('about')), api_level: 7 }),
  'GET /hub/v1/features': () => {
    const list = JSON.parse(fixture(LANG === 'en' ? 'features-en' : 'features'));
    list.features = list.features.map((f) => (f.name === 'handoff_signing' ? { ...f, on: true, served: true } : f));
    return JSON.stringify(list);
  },
  'GET /hub/v1/features/connectors/settings': () => fixture('feature-settings-connectors-signed-in'),
  'GET /hub/v1/handoff-trust': () => fixture('handoff-trust'),
  'POST /hub/v1/features/connectors/sign-in/complete': () =>
    JSON.stringify({
      sign_in: { status: 'connected', name: 'qonto', account: 'alex@example.com' },
      feature: JSON.parse(fixture('features')).features.find((f) => f.name === 'connectors'),
      settings: JSON.parse(fixture('feature-settings-connectors-signed-in')).settings,
    }),
};
const openWork = () => window.localStorage.setItem('lineup.features.open-groups.v1', JSON.stringify(['work_code']));
const openConnectors = (page) => page.getByRole('button', { name: /Configurer Connecteurs/ }).click();
const SIGN_IN_SCREENS = [
  { name: 'features-connectors', path: '/lineup/settings/features', api: LEVEL_7_API, init: openGroups, act: openConnectors },
  {
    name: 'features-connectors-sign-in',
    path: '/lineup/settings/features',
    api: LEVEL_7_API,
    init: openGroups,
    act: async (page) => {
      await openConnectors(page);
      await page.getByRole('button', { name: 'Se connecter à un service' }).click();
      await page.getByLabel('Nom court', { exact: true }).last().fill('bank');
      await page.getByLabel(/Affiché comme/).last().fill('Ma banque');
      await page.getByLabel('Adresse du serveur MCP').last().fill('https://mcp.bank.example/mcp');
      await page.getByRole('button', { name: 'Ouvrir la page de connexion' }).scrollIntoViewIfNeeded();
    },
  },
  {
    name: 'connectors-callback',
    path: '/lineup/connectors/callback?code=demo-code&state=demo-state-0123456789abcdef',
    api: LEVEL_7_API,
  },
  {
    name: 'features-computers',
    path: '/lineup/settings/features',
    api: LEVEL_7_API,
    init: openWork,
    act: (page) => page.getByRole('button', { name: /Ordinateurs de/ }).click(),
  },
];

const FEATURES_SCREENS = [
  ...SERVER_ADD_SCREENS,
  ...SIGN_IN_SCREENS,
  { name: 'features', path: '/lineup/settings/features', api: FEATURES_API },
  { name: 'features-open', path: '/lineup/settings/features', api: FEATURES_API, init: openGroups },
  { name: 'features-end', path: '/lineup/settings/features', api: FEATURES_API, init: openGroups, scrollToEnd: true },
  {
    name: 'features-search',
    path: '/lineup/settings/features',
    api: FEATURES_API,
    act: (page) => page.getByRole('searchbox').fill('notif'),
  },
  { name: 'features-compat', path: '/lineup/settings/features', api: { 'GET /hub/v1/features': () => fixture('features-compat') } },
  // A Configure sheet (§2.8): Home Assistant set up, its token shown as set; then a new address
  // without the token, which the hub refuses under it.
  {
    name: 'features-configure',
    path: '/lineup/settings/features',
    api: CONFIGURE_API,
    init: openHome,
    act: (page) => page.getByRole('button', { name: 'Configurer Home Assistant' }).click(),
  },
  {
    name: 'features-configure-error',
    path: '/lineup/settings/features',
    api: CONFIGURE_API,
    init: openHome,
    act: async (page) => {
      await page.getByRole('button', { name: 'Configurer Home Assistant' }).click();
      await page.getByLabel('Adresse').fill('http://192.168.1.99:8123');
      await page.getByRole('button', { name: 'Enregistrer' }).click();
    },
  },
  {
    name: 'features-configure-telegram',
    path: '/lineup/settings/features',
    api: CONFIGURE_API,
    init: openGroups,
    act: (page) => page.getByRole('switch', { name: 'Telegram' }).click({ force: true }),
  },
];

// Rappels and Handoffs, each with a note open beside its list.
const NOTES_SCREENS = [
  { name: 'reminders', path: '/lineup/reminder/2026-11-20-appeler-le-comptable' },
  { name: 'handoffs', path: '/lineup/handoff/2026-11-26-fix-the-importer' },
  { name: 'handoff-plain', path: '/lineup/handoff/2026-11-25-payments-review' },
  { name: 'reminder-form', path: '/lineup/reminder/2026-11-01-vitamines', click: 'Modifier' },
  { name: 'reminder-snooze', path: '/lineup/reminder/2026-11-20-appeler-le-comptable', click: 'Reporter' },
  { name: 'handoff-new', path: '/lineup/handoff', click: 'Nouveau handoff' },
];

async function launch() {
  const options = { headless: true };
  if (process.env.LINEUP_CHROMIUM) return chromium.launch({ ...options, executablePath: process.env.LINEUP_CHROMIUM });
  if (process.env.LINEUP_BROWSER_CHANNEL) return chromium.launch({ ...options, channel: process.env.LINEUP_BROWSER_CHANNEL });
  try {
    return await chromium.launch(options);
  } catch {
    return chromium.launch({ ...options, channel: 'chrome' });
  }
}

// `LINEUP_SHOTS=session,search` takes only the screens whose name starts with one of these.
const ONLY = process.env.LINEUP_SHOTS?.split(',').filter(Boolean) ?? [];

async function shoot(
  browser,
  base,
  { name, path, scheme, width, height, signedIn, scrollToEnd = false, click = null, act, init, settleMs = 300, api = {}, now = NOW },
) {
  if (ONLY.length > 0 && !ONLY.some((prefix) => name.startsWith(prefix))) return null;
  if (LANG !== 'fr' && (click || act)) return null;
  const context = await browser.newContext({
    viewport: { width, height },
    colorScheme: scheme,
    locale: LOCALES[LANG],
    timezoneId: 'Europe/Paris',
    // Requests from a service worker would skip the mock below.
    serviceWorkers: 'block',
  });
  const page = await context.newPage();
  await page.clock.setFixedTime(now);
  if (signedIn) {
    await page.addInitScript((value) => window.localStorage.setItem('lineup.session.v1', value), JSON.stringify(session));
  }
  await page.addInitScript((value) => window.localStorage.setItem('lineup.language.v1', value), JSON.stringify(LANG));
  if (init) await page.addInitScript(init, now.getTime());
  await page.route('**/hub/v1/**', (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const key = `${request.method()} ${url.pathname}`;
    const answer = api[key] ?? API[key];
    if (!answer) {
      return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"Not found.","code":"not_found"}' });
    }
    const body = answer(url, request);
    // A route may answer `{ status, contentType, body }` (an image, a 202).
    if (body && typeof body === 'object' && !Buffer.isBuffer(body)) return route.fulfill({ contentType: 'application/json', status: 200, ...body });
    return route.fulfill({ status: 200, contentType: 'application/json', body });
  });
  await page.goto(`${base}${path}`);
  await page.waitForLoadState('networkidle');
  if (signedIn) await page.getByRole('heading', { level: 1 }).first().waitFor();
  // Let fonts and the first paint settle: an early capture can repeat a tile of the page.
  await page.evaluate(() => document.fonts.ready);
  if (scrollToEnd) {
    await page.evaluate(() => {
      const content = document.querySelector('.shell__content');
      if (content) content.scrollTop = content.scrollHeight;
    });
  }
  // A button to press first, by its accessible name: a dialog's screenshot.
  if (click) await page.getByRole('button', { name: click, exact: true }).first().click();
  if (act) {
    await act(page);
    await page.waitForLoadState('networkidle');
  }
  await page.waitForTimeout(settleMs);
  const file = join(out, `${name}${LANG === 'fr' ? '' : `-${LANG}`}-${scheme}-${width}.png`);
  await page.screenshot({ path: file, fullPage: false });
  await context.close();
  return file;
}

const server = await preview({ root, preview: { port: 4173, strictPort: false } });
const base = server.resolvedUrls.local[0].replace(/\/$/, '').replace(/\/lineup$/, '');
mkdirSync(out, { recursive: true });
const browser = await launch();
const files = [];
try {
  for (const scheme of SCHEMES) {
    for (const [width, height] of SIZES) {
      files.push(await shoot(browser, base, { name: 'today', path: '/lineup/today', scheme, width, height, signedIn: true }));
    }
    files.push(
      await shoot(browser, base, {
        name: 'today-end',
        path: '/lineup/today',
        scheme,
        width: 1280,
        height: 800,
        signedIn: true,
        scrollToEnd: true,
      }),
    );
    // « Nouveautés »: « Marquer comme lu » on a row (hovered), then « Tout marquer lu » pressed.
    const news = (page) => page.getByRole('region', { name: 'Nouveautés' });
    for (const width of [1280, 420]) {
      files.push(
        await shoot(browser, base, {
          name: 'today-news',
          path: '/lineup/today',
          scheme,
          width,
          height: 800,
          signedIn: true,
          act: async (page) => {
            await news(page).scrollIntoViewIfNeeded();
            await news(page).getByRole('button', { name: 'Marquer comme lu' }).first().hover();
          },
        }),
      );
    }
    files.push(
      await shoot(browser, base, {
        name: 'today-news-read-all',
        path: '/lineup/today',
        scheme,
        width: 1280,
        height: 800,
        signedIn: true,
        act: async (page) => {
          await news(page).scrollIntoViewIfNeeded();
          await news(page).getByRole('button', { name: 'Tout marquer lu' }).click();
        },
      }),
    );
    files.push(await shoot(browser, base, { name: 'pairing', path: '/lineup/pair', scheme, width: 1280, height: 800, signedIn: false }));
    for (const screen of NOTES_SCREENS) {
      files.push(await shoot(browser, base, { ...screen, scheme, width: 1280, height: 800, signedIn: true }));
    }
    const wide = { scheme, width: 1280, height: 800, signedIn: true };
    files.push(await shoot(browser, base, { ...wide, name: 'sessions', path: '/lineup/session' }));
    files.push(await shoot(browser, base, { ...wide, name: 'session-transcript', path: `/lineup/session/${SESSION}?m=6` }));
    files.push(
      await shoot(browser, base, {
        ...wide,
        name: 'session-find',
        path: `/lineup/session/${SESSION}`,
        act: async (page) => {
          await page.getByRole('button', { name: 'Chercher', exact: true }).click();
          await page.getByRole('textbox', { name: 'Chercher dans la session' }).fill('import');
          await page.getByRole('button', { name: 'Sommaire' }).click();
        },
      }),
    );
    files.push(await shoot(browser, base, { ...wide, name: 'session-agent', path: `/lineup/session/${SESSION}?agent=agent-a7c1` }));
    files.push(
      await shoot(browser, base, {
        ...wide,
        name: 'session-delegate',
        path: `/lineup/session/${SESSION}`,
        act: (page) => page.getByRole('button', { name: 'Confier à Claude' }).first().click(),
      }),
    );
    files.push(await shoot(browser, base, { ...wide, name: 'sessions-search', path: '/lineup/session?q=importer' }));
    files.push(await shoot(browser, base, { ...wide, name: 'search', path: '/lineup/search?q=import' }));
    files.push(await shoot(browser, base, { ...wide, name: 'search-empty', path: '/lineup/search' }));
    files.push(
      await shoot(browser, base, {
        ...wide,
        name: 'palette',
        path: '/lineup/today',
        act: async (page) => {
          await page.keyboard.press('Control+k');
          await page.keyboard.type('widgets');
        },
      }),
    );
    // The canvas settles (500 ms) and flies to a deep-linked fiche (450 ms) before the capture.
    files.push(await shoot(browser, base, { name: 'knowledge', path: '/lineup/note', scheme, width: 1280, height: 800, signedIn: true, settleMs: 1200 }));
    files.push(
      await shoot(browser, base, {
        name: 'knowledge-fiche',
        path: '/lineup/note/acme-deploy-window',
        scheme,
        width: 1280,
        height: 800,
        signedIn: true,
        settleMs: 1500,
      }),
    );
    for (const screen of ASSISTANT_SCREENS) {
      files.push(await shoot(browser, base, { ...wide, ...screen }));
      if (screen.name === 'assistant-card') files.push(await shoot(browser, base, { ...wide, ...screen, width: 390, height: 844 }));
    }
    for (const screen of FEATURES_SCREENS) {
      files.push(await shoot(browser, base, { ...wide, ...screen }));
      files.push(await shoot(browser, base, { ...wide, ...screen, width: 420, height: 844 }));
    }
    for (const screen of NIGHT_SCREENS) {
      files.push(await shoot(browser, base, { ...wide, ...screen }));
      files.push(await shoot(browser, base, { ...wide, ...screen, width: 390, height: 844 }));
    }
    for (const screen of PLACES_SCREENS) {
      files.push(await shoot(browser, base, { ...wide, ...screen }));
      files.push(await shoot(browser, base, { ...wide, ...screen, width: 390, height: 844 }));
    }
    for (const { narrow, ...screen } of PERSO_SCREENS) {
      files.push(await shoot(browser, base, { ...wide, ...screen }));
      if (narrow) files.push(await shoot(browser, base, { ...wide, ...screen, width: 420 }));
    }
    for (const { narrow, variant, ...screen } of CHAT_SCREENS) {
      const chat = { ...wide, ...screen, api: chatApi(variant), settleMs: 600 };
      files.push(await shoot(browser, base, chat));
      if (narrow) files.push(await shoot(browser, base, { ...chat, width: 420 }));
    }
  }
} finally {
  await browser.close();
  await server.close();
}
for (const file of files) if (file) console.log(file);
