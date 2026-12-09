// Screenshots of Followed repositories against a mock hub: `npm run build && node scripts/screenshots-repos.mjs`.
//
// Same setup as screenshots-dev.mjs (vite preview of dist/, /hub/v1 answered from the fixtures,
// fictional accounts and repositories, the clock pinned to their day), the app in English.
// Writes repos-<shot>.png to screenshots/, or to LINEUP_SHOTS_DIR, each name after LINEUP_SHOTS_PREFIX.

import { mkdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { preview } from 'vite';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..');
const fixtures = join(root, 'src', 'test', 'responses');
const out = process.env.LINEUP_SHOTS_DIR || join(root, 'screenshots');
const fixture = (name) => readFileSync(join(fixtures, `${name}.json`), 'utf8');

const NOW = new Date('2026-12-09T14:35:00Z');

const pair = JSON.parse(fixture('device-pair'));
const session = { token: pair.token, device: { ...pair.device, name: 'Laptop', platform: 'mac', machine: 'mac' } };
const about = JSON.stringify({ ...JSON.parse(fixture('about')), api_level: 4, version: '1.5.0' });
const accounts = JSON.parse(fixture('dev-accounts'));
const signingIn = {
  ...accounts.accounts[0],
  id: 'gitlab-gitlab.com',
  provider: 'gitlab',
  host: 'gitlab.com',
  label: 'GitLab',
  login: null,
  has_token: false,
  signing_in: true,
  followed: 0,
};
const device = {
  user_code: 'WDJB-MJHT',
  verification_uri: 'https://gitlab.com/oauth/device',
  verification_uri_complete: null,
  interval: 5,
  expires_in: 900,
};

const API = {
  'GET /hub/v1/overview': () => fixture('overview'),
  'GET /hub/v1/about': () => about,
  'GET /hub/v1/devices/me': () => JSON.stringify({ device: session.device }),
  'GET /hub/v1/dev': () => fixture('dev'),
  'GET /hub/v1/dev/accounts': () => fixture('dev-accounts'),
  'GET /hub/v1/dev/repos': () => fixture('dev-repos'),
  'GET /hub/v1/dev/accounts/github-github.com/repos': () => fixture('dev-provider-repos'),
  'POST /hub/v1/dev/accounts': () => JSON.stringify({ account: signingIn, device }),
  'POST /hub/v1/dev/accounts/gitlab-gitlab.com/device/poll': () => JSON.stringify({ state: 'pending', account: signingIn }),
};

const addGitLab = async (page) => {
  await page.getByRole('button', { name: 'Add an account' }).click();
  await page.getByRole('radio', { name: 'GitLab' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Add', exact: true }).click();
  await page.getByText('WDJB-MJHT').waitFor();
};

const SHOTS = [
  { name: 'repos-light-1280', path: '/lineup/settings/repos', scheme: 'light', width: 1280, height: 1000 },
  { name: 'repos-light-420', path: '/lineup/settings/repos', scheme: 'light', width: 420, height: 900 },
  { name: 'repos-dark-1280', path: '/lineup/settings/repos', scheme: 'dark', width: 1280, height: 1000 },
  { name: 'repos-device-code', path: '/lineup/settings/repos', scheme: 'light', width: 1280, height: 800, act: addGitLab },
  { name: 'repos-first-run', path: '/lineup/today', scheme: 'light', width: 1280, height: 800, firstRun: true, ready: 'Do you code?' },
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

async function shoot(browser, base, { name, path, scheme, width, height, act, firstRun = false, ready = 'Followed repositories' }) {
  const context = await browser.newContext({
    viewport: { width, height },
    colorScheme: scheme,
    locale: 'en-GB',
    timezoneId: 'Europe/Paris',
    serviceWorkers: 'block',
  });
  const page = await context.newPage();
  await page.clock.setFixedTime(NOW);
  await page.addInitScript(
    ([value, pending]) => {
      window.localStorage.setItem('lineup.session.v1', value);
      window.localStorage.setItem('lineup.language.v1', JSON.stringify('en'));
      window.localStorage.setItem('lineup.repos.first-run.v1', JSON.stringify(pending ? 'pending' : 'done'));
    },
    [JSON.stringify(session), firstRun],
  );
  await page.route('**/hub/v1/**', (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const answer = API[`${request.method()} ${decodeURIComponent(url.pathname)}`];
    if (!answer) {
      return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"Not found.","code":"not_found"}' });
    }
    return route.fulfill({ status: request.method() === 'POST' && url.pathname.endsWith('/accounts') ? 201 : 200, contentType: 'application/json', body: answer() });
  });
  await page.goto(`${base}${path}`);
  await page.waitForLoadState('networkidle');
  await page.getByText(ready, { exact: false }).first().waitFor();
  if (!firstRun) await page.getByText('acme/docs-site').first().waitFor();
  if (act) await act(page);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
  const file = join(out, `${process.env.LINEUP_SHOTS_PREFIX ?? ''}${name}.png`);
  await page.screenshot({ path: file, fullPage: false });
  await context.close();
  return file;
}

const server = await preview({ root, preview: { port: 4175, strictPort: false } });
const base = server.resolvedUrls.local[0].replace(/\/$/, '').replace(/\/lineup$/, '');
mkdirSync(out, { recursive: true });
const browser = await launch();
const files = [];
try {
  for (const shot of SHOTS) files.push(await shoot(browser, base, shot));
} finally {
  await browser.close();
  await server.close();
}
for (const file of files) console.log(file);
