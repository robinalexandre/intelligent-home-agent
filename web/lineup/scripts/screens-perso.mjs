// The Perso screens of `npm run screenshots`: their mock answers and their shots, one block
// per feature. `fixture(name)` reads src/test/responses/<name>.json.

import { readFileSync } from 'node:fs';

const WATCH_FIXTURES = ['watch', 'watch-flights', 'watch-flat', 'watch-coffee', 'watch-hotel', 'watch-car'];
const watchId = (name) =>
  JSON.parse(readFileSync(new URL(`../src/test/responses/${name}.json`, import.meta.url), 'utf8')).watch.id;
const BIKE = watchId('watch');
const CAR = watchId('watch-car');
/** The day the watches' fixtures were written. */
const WATCHES_NOW = new Date('2026-12-09T10:00:00Z');

/** Extra mock routes: `"METHOD /hub/v1/path": (url) => body`. */
export function persoApi(fixture) {
  return {
    // --- sport
    'GET /hub/v1/logs': () => fixture('logs'),
    'GET /hub/v1/logs/b314700461e0': () => fixture('log'),
    'GET /hub/v1/guides/programme-haut-du-corps': () => fixture('guide-workout'),
    'GET /hub/v1/exercises/history': () => fixture('exercise-history'),
    'GET /hub/v1/images/847a90a36fa88b38bb3a8fcb607a1854252f02c1329d0a1cbc9913eadb226261.png': () => ({
      contentType: 'image/svg+xml',
      body: EXERCISE_PICTURE,
    }),
    // --- recipes
    'GET /hub/v1/guides/poulet-riz-brocoli': () => fixture('guide-recipe'),
    'GET /hub/v1/guides/detartrer-la-machine-a-cafe': () => fixture('guide-steps'),
    // --- meals
    'GET /hub/v1/meals': (url) => {
      const day = JSON.parse(fixture('meals'));
      const date = url.searchParams.get('date');
      if (!date || date === day.date) return JSON.stringify(day);
      // Another day: its meals from the fixture, moved to that date, and the days before it.
      const summary = day.days.find((d) => d.date === date);
      const meals = summary ? day.meals.slice(0, summary.meals).map((meal) => ({ ...meal, date, photo: '' })) : [];
      return JSON.stringify({
        ...day,
        date,
        meals,
        totals: summary ? { ...summary, estimated: meals.length } : { ...day.totals, protein_g: 0, kcal: 0, fat_g: 0, carbs_g: 0, meals: 0, estimated: 0 },
        days: day.days.filter((d) => d.date <= date),
      });
    },
    'GET /hub/v1/meal-photos/edd42db4af31034e794dd5fa25aff1bc9be3a6dcbb35481e440ce674acbbbb8c.jpg': () => ({
      contentType: 'image/svg+xml',
      body: MEAL_PHOTO,
    }),
    // --- timers and tasks
    // --- mails: the hub writes its sentences in the language asked
    'GET /hub/v1/mail/automations/rules': (url) => fixture(url.searchParams.get('lang') === 'en' ? 'mail-rules-en' : 'mail-rules'),
    'GET /hub/v1/mail/automations/activity': (url) =>
      fixture(url.searchParams.get('lang') === 'en' ? 'mail-activity-en' : 'mail-activity'),
    // --- watches: the hub sends data only; each watch by its id
    'GET /hub/v1/watches': () => fixture('watches'),
    ...Object.fromEntries(
      WATCH_FIXTURES.flatMap((name) => {
        const body = fixture(name);
        const id = JSON.parse(body).watch.id;
        return [
          [`GET /hub/v1/watches/${id}`, () => body],
          [`POST /hub/v1/watches/${id}/seen`, () => JSON.stringify({ watch: JSON.parse(body).watch })],
        ];
      }),
    ),
    // --- accounts: Microsoft's sign-in stays waiting, so its code shows
    'GET /hub/v1/accounts': () => fixture('accounts'),
    'POST /hub/v1/accounts/oauth/microsoft': () => fixture('accounts-flow-microsoft'),
    'GET /hub/v1/accounts/flows/f_5e2c90ab14f7': () => fixture('accounts-flow-microsoft'),
  };
}

/**
 * Shots at 1280 × 800 (and 420 × 800 with `narrow: true`), in light and dark: `{ name, path,
 * click?, act?, settleMs?, scrollToEnd?, init? }`. `init` runs in the page before the app
 * (to seed localStorage: a saved run, timers).
 */
export const PERSO_SCREENS = [
  // --- sport
  { name: 'sport', path: '/lineup/sport', narrow: true },
  { name: 'sport-history-day', path: '/lineup/sport?day=2026-11-24', narrow: true },
  { name: 'sport-programme', path: '/lineup/guide/programme-haut-du-corps' },
  { name: 'sport-exercise', path: '/lineup/guide/programme-haut-du-corps', act: (page) => page.getByRole('button', { name: /Gainage/ }).first().click() },
  { name: 'sport-log-form', path: '/lineup/log/b314700461e0' },
  { name: 'sport-new-log', path: '/lineup/sport', click: 'Séance faite' },
  { name: 'sport-runner-work', path: '/lineup/workout/programme-haut-du-corps/0', init: seedRun(5), narrow: true },
  { name: 'sport-runner-timed', path: '/lineup/workout/programme-haut-du-corps/0', init: seedRun(9) },
  {
    name: 'sport-runner-rest',
    path: '/lineup/workout/programme-haut-du-corps/0',
    init: seedRun(5),
    act: (page) => page.getByRole('button', { name: 'Fait, exercice suivant' }).click(),
  },
  {
    name: 'sport-bilan',
    path: '/lineup/workout/programme-haut-du-corps/0',
    init: seedRun(9),
    act: async (page) => {
      await page.getByRole('button', { name: 'Fin', exact: true }).click();
      await page.getByRole('button', { name: 'Terminer', exact: true }).click();
    },
  },
  // --- recipes
  {
    name: 'recipes',
    path: '/lineup/guide/poulet-riz-brocoli',
    narrow: true,
    // A step under way, a running timer and two ticked ingredients.
    init: (now) => {
      window.localStorage.setItem(
        'lineup.cooking.v1',
        JSON.stringify({ 'poulet-riz-brocoli': { index: 1, total: 5, title: 'Poulet, riz et brocoli', kind: 'recipe', updated: now } }),
      );
      window.localStorage.setItem(
        'lineup.timers.v1',
        JSON.stringify([
          { key: 'poulet-riz-brocoli:1', label: 'Riz', guide: 'Poulet, riz et brocoli', guideId: 'poulet-riz-brocoli', total: 660, end: now + 452000, remaining: null, done: false, created: now },
        ]),
      );
      window.localStorage.setItem('lineup.checklist.v1', JSON.stringify({ 'poulet-riz-brocoli': [1, 3] }));
    },
  },
  { name: 'guides', path: '/lineup/guide/detartrer-la-machine-a-cafe' },
  { name: 'recipes-stepper', path: '/lineup/guide/poulet-riz-brocoli?cook=1&step=1' },
  {
    name: 'recipes-meal',
    path: '/lineup/guide/poulet-riz-brocoli',
    act: async (page) => {
      await page.getByRole('button', { name: 'Plus', exact: true }).click();
      await page.getByRole('menuitem', { name: 'Ajouter comme repas' }).click();
    },
  },
  {
    name: 'recipes-edit',
    path: '/lineup/guide/poulet-riz-brocoli',
    act: async (page) => {
      await page.getByRole('button', { name: 'Plus', exact: true }).click();
      await page.getByRole('menuitem', { name: 'Modifier' }).click();
    },
  },
  {
    name: 'recipes-ask',
    path: '/lineup/guide/poulet-riz-brocoli',
    act: async (page) => {
      await page.getByRole('button', { name: 'Plus', exact: true }).click();
      await page.getByRole('menuitem', { name: 'Demander à Sam' }).click();
    },
  },
  // --- activity
  { name: 'activity', path: '/lineup/activity', narrow: true },
  { name: 'activity-new', path: '/lineup/activity', click: 'Nouvel objectif' },
  // --- meals
  { name: 'meals', path: '/lineup/meals', narrow: true },
  { name: 'meals-previous-day', path: '/lineup/meals/2026-11-24' },
  { name: 'meals-sheet', path: '/lineup/meals', click: 'Noter sans photo' },
  {
    name: 'meals-correct',
    path: '/lineup/meals',
    act: async (page) => {
      await page.getByRole('button', { name: 'Actions du repas' }).first().click();
      await page.getByRole('menuitem', { name: 'Corriger l’estimation…' }).click();
    },
  },
  {
    name: 'meals-photo',
    path: '/lineup/meals',
    act: (page) => page.locator('.meal-card__photo').first().click(),
  },
  // --- timers and tasks
  { name: 'timers', path: '/lineup/timers', init: seedTimers, narrow: true },
  { name: 'timers-empty', path: '/lineup/timers' },
  { name: 'timers-new', path: '/lineup/timers', click: 'Nouveau minuteur' },
  { name: 'tasks', path: '/lineup/tasks', narrow: true },
  {
    name: 'tasks-unfolded',
    path: '/lineup/tasks',
    act: async (page) => {
      await page.getByRole('button', { name: /Bilan du soir/ }).click();
      await page.getByRole('button', { name: /Faites/ }).click();
    },
  },
  // --- mails
  { name: 'mails', path: '/lineup/mails', narrow: true },
  { name: 'mails-end', path: '/lineup/mails', scrollToEnd: true, narrow: true },
  { name: 'mails-delete', path: '/lineup/mails', act: (page) => page.getByRole('button', { name: 'Supprimer' }).first().click() },
  // --- watches, on the fixtures' day
  { name: 'watches', path: '/lineup/watches', now: WATCHES_NOW, narrow: true },
  { name: 'watch-bike', path: `/lineup/watch/${BIKE}`, now: WATCHES_NOW },
  { name: 'watch-bike-end', path: `/lineup/watch/${BIKE}`, now: WATCHES_NOW, scrollToEnd: true },
  { name: 'watch-car', path: `/lineup/watch/${CAR}`, now: WATCHES_NOW },
  { name: 'watch-new', path: '/lineup/watches', now: WATCHES_NOW, click: 'Nouvelle veille', settleMs: 1200 },
  { name: 'watch-delete', path: `/lineup/watch/${BIKE}`, now: WATCHES_NOW, click: 'Supprimer' },
  // --- accounts (Réglages › Comptes)
  { name: 'accounts', path: '/lineup/settings/accounts', narrow: true },
  { name: 'accounts-calendars', path: '/lineup/settings/accounts', narrow: true, act: (page) => page.getByTestId('calendar-acc_3f9a1c2b-home').evaluate((row) => row.closest('.form-section')?.scrollIntoView({ block: 'start' })) },
  { name: 'accounts-providers', path: '/lineup/settings/accounts', click: 'Ajouter un compte', narrow: true },
  {
    name: 'accounts-services',
    path: '/lineup/settings/accounts',
    narrow: true,
    act: async (page) => {
      await page.getByRole('button', { name: 'Ajouter un compte' }).click();
      await page.getByRole('button', { name: /^Google/ }).click();
    },
  },
  {
    name: 'accounts-password',
    path: '/lineup/settings/accounts',
    narrow: true,
    act: async (page) => {
      await page.getByRole('button', { name: 'Ajouter un compte' }).click();
      await page.getByRole('button', { name: /^iCloud/ }).click();
      await page.getByRole('button', { name: 'Continuer' }).click();
      await page.getByLabel('Adresse e-mail').fill('sam@example.com');
    },
  },
  {
    name: 'accounts-microsoft',
    path: '/lineup/settings/accounts',
    narrow: true,
    act: async (page) => {
      await page.getByRole('button', { name: 'Ajouter un compte' }).click();
      await page.getByRole('button', { name: /^Outlook/ }).click();
      await page.getByRole('button', { name: 'Se connecter avec Microsoft' }).click();
      await page.getByTestId('user-code').waitFor();
    },
  },
  { name: 'today-perso', path: '/lineup/today', init: (now) => window.localStorage.setItem('lineup.scope', 'perso'), narrow: true },
  {
    name: 'today-perso-timer',
    path: '/lineup/today',
    init: (now) => {
      window.localStorage.setItem('lineup.scope', 'perso');
      window.localStorage.setItem(
        'lineup.timers.v1',
        JSON.stringify([
          { key: 'poulet-riz-brocoli:2', label: 'Poulet au four', guide: 'Poulet, riz et brocoli', guideId: 'poulet-riz-brocoli', total: 1200, end: now + 754000, remaining: null, done: false, created: now - 446000 },
          { key: 'free:the', label: 'Thé', guide: null, guideId: null, total: 240, end: now + 1500000, remaining: null, done: false, created: now },
        ]),
      );
    },
  },
];

/** Two timers counting, one paused and one ringing, on Minuteurs. */
function seedTimers(now) {
  window.localStorage.setItem(
    'lineup.timers.v1',
    JSON.stringify([
      { key: 'free:oeufs', label: 'Œufs mollets', guide: null, guideId: null, total: 360, end: null, remaining: 0, done: true, created: now - 360000 },
      { key: 'poulet-riz-brocoli:1', label: 'Riz', guide: 'Poulet, riz et brocoli', guideId: 'poulet-riz-brocoli', total: 660, end: now + 452000, remaining: null, done: false, created: now - 208000 },
      { key: 'poulet-riz-brocoli:2', label: 'Poulet au four', guide: 'Poulet, riz et brocoli', guideId: 'poulet-riz-brocoli', total: 1200, end: now + 754000, remaining: null, done: false, created: now - 446000 },
      { key: 'free:the', label: 'Thé', guide: null, guideId: null, total: 240, end: null, remaining: 95000, done: false, created: now - 145000 },
    ]),
  );
}

// A plate drawn in SVG stands in for the lunch photo of the fixtures.
const MEAL_PHOTO = `<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1000" viewBox="0 0 1600 1000">
<defs><radialGradient id="t" cx="50%" cy="45%" r="75%"><stop offset="0" stop-color="#c79a6b"/><stop offset="1" stop-color="#6e4a2c"/></radialGradient></defs>
<rect width="1600" height="1000" fill="url(#t)"/>
<circle cx="800" cy="500" r="400" fill="#f4f1ea"/><circle cx="800" cy="500" r="330" fill="#fbf9f4"/>
<ellipse cx="700" cy="560" rx="170" ry="120" fill="#f7f2e4"/><ellipse cx="690" cy="545" rx="140" ry="95" fill="#fffdf6"/>
<g fill="#d99a4e"><rect x="820" y="330" width="120" height="80" rx="18" transform="rotate(-12 880 370)"/><rect x="900" y="420" width="110" height="78" rx="18" transform="rotate(9 955 459)"/><rect x="800" y="440" width="100" height="72" rx="16"/></g>
<g fill="#3f8a3a"><circle cx="900" cy="620" r="48"/><circle cx="960" cy="590" r="40"/><circle cx="850" cy="660" r="38"/><circle cx="950" cy="660" r="36"/></g>
</svg>`;

// A plank drawn in SVG stands in for the Gainage picture of the workout fixture.
const EXERCISE_PICTURE = `<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1000" viewBox="0 0 1600 1000">
<rect width="1600" height="1000" fill="#e9edf2"/><rect y="760" width="1600" height="240" fill="#c9d2dc"/>
<g stroke="#2b3440" stroke-width="34" stroke-linecap="round" fill="none"><path d="M430 620 L1150 560"/><path d="M1150 560 L1280 760"/><path d="M470 640 L520 760 L640 760"/></g>
<circle cx="380" cy="600" r="58" fill="#2b3440"/>
</svg>`;

/**
 * Seeds a run of Séance A saved a minute ago at timeline step `index`, the warm-up done. Built
 * as source text: Playwright sends an init script as its text, so it cannot close over `index`.
 */
function seedRun(step) {
  // Only a whole number ever goes into the text.
  const index = Math.trunc(Number(step));
  return new Function(
    'now',
    `window.localStorage.setItem('lineup.run.v1', JSON.stringify({
      guideId: 'programme-haut-du-corps', session: 0, sessionName: 'Séance A', guideTitle: 'Programme haut du corps',
      index: ${index}, total: 28, startedAt: now - 300000, updated: now - 60000,
      state: { run: { session: 0, index: ${index}, done: [1, 3, 5, 7], efforts: { '1:0': [{ round: 1, rpe: 6, note: '' }] },
        startedAt: now - 300000, updated: now - 60000 },
        stepEndsAt: null, pausedRemaining: 26000, stepLength: 0, stepStartedAt: now - 20000, prompt: null, finished: null }
    }));`,
  );
}
