import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { matchRoutes } from 'react-router';
import { describe, expect, it } from 'vitest';
import { DEEP_LINKS, paths, webPathOf, webUrlOf, type DeepLinkKind } from './links';
import { appRoutes } from './routes';

// Tests run from web/lineup (vitest's root).
const DEEP_LINK_SWIFT = join(process.cwd(), '..', '..', 'apple', 'App', 'Shared', 'Navigation', 'DeepLink.swift');
// The native app lives next to this one only where it is built; elsewhere its check is skipped.
const NATIVE_APP = existsSync(DEEP_LINK_SWIFT);

/** Every `hub://<kind>` the native app parses or writes, read from DeepLink.swift itself. */
function nativeKinds(): string[] {
  const source = readFileSync(DEEP_LINK_SWIFT, 'utf8');
  const parsed = [...source.matchAll(/case "([a-z]+)"/g)].map((match) => match[1]!);
  const written = [...source.matchAll(/components\.host = "([a-z]+)"/g)].map((match) => match[1]!);
  return [...new Set([...parsed, ...written])].sort();
}

/** A concrete path for a pattern: `pr/:id` -> `/pr/x`. */
function sample(pattern: string): string {
  return `/${pattern
    .replace(':guideId', 'g_1')
    .replace(':session', '0')
    .replace(':day?', '2026-11-26')
    .replace(':id', 'widgets-412-117f2240')}`;
}

function routeOf(path: string) {
  const matches = matchRoutes(appRoutes, path);
  return matches?.[matches.length - 1]?.route;
}

describe('deep links', () => {
  it.skipIf(!NATIVE_APP)('reads the kinds of DeepLink.swift', () => {
    expect(nativeKinds()).toEqual(
      expect.arrayContaining(['pr', 'review', 'run', 'issue', 'reminder', 'handoff', 'session', 'guide', 'note']),
    );
  });

  it.skipIf(!NATIVE_APP)('has a web path for every kind of DeepLink.swift, and no other', () => {
    expect(Object.keys(DEEP_LINKS).sort()).toEqual(nativeKinds());
  });

  it.each(Object.entries(DEEP_LINKS))('routes hub://%s to a screen, never to "not found"', (_kind, pattern) => {
    const route = routeOf(sample(pattern));
    expect(route).toBeDefined();
    expect(route?.path).not.toBe('*');
  });

  it('maps a hub:// link to the same path under /lineup', () => {
    expect(webPathOf('hub://pr/widgets-412-117f2240')).toBe('/pr/widgets-412-117f2240');
    expect(webPathOf('hub://session/3f2a?m=12')).toBe('/session/3f2a?m=12');
    expect(webPathOf('hub://meals/2026-11-26?new=photo')).toBe('/meals/2026-11-26?new=photo');
    expect(webPathOf('hub://meals')).toBe('/meals');
    expect(webPathOf('hub://workout/g_1/2')).toBe('/workout/g_1/2');
    expect(webPathOf('hub://pair?host=assistant-agent.cloud&code=ABCDE12345')).toBe(
      '/pair?host=assistant-agent.cloud&code=ABCDE12345',
    );
    expect(webUrlOf('hub://note/kb-1', 'https://assistant-agent.cloud')).toBe('https://assistant-agent.cloud/lineup/note/kb-1');
    expect(webPathOf('hub://portrait')).toBe('/portrait');
    expect(webPathOf('hub://dreams')).toBe('/dreams');
    expect(webPathOf('hub://places')).toBe('/places');
  });

  it('refuses what is not a known hub:// link', () => {
    expect(webPathOf('hub://unknown/x')).toBeNull();
    expect(webPathOf('https://assistant-agent.cloud/lineup/pr/x')).toBeNull();
    expect(webPathOf('pr/x')).toBeNull();
  });

  it('builds the same paths the links map to', () => {
    const cases: [DeepLinkKind, string, string][] = [
      ['pr', paths.pr('a b'), 'hub://pr/a%20b'],
      ['review', paths.review('r1'), 'hub://review/r1'],
      ['run', paths.run('b_1'), 'hub://run/b_1'],
      ['deployment', paths.deployment('d_1a2b3c4d'), 'hub://deployment/d_1a2b3c4d'],
      ['issue', paths.issue('i1'), 'hub://issue/i1'],
      ['reminder', paths.reminder('x'), 'hub://reminder/x'],
      ['handoff', paths.handoff('h'), 'hub://handoff/h'],
      ['session', paths.session('s', 3), 'hub://session/s?m=3'],
      ['guide', paths.guide('g'), 'hub://guide/g'],
      ['log', paths.log('b314700461e0'), 'hub://log/b314700461e0'],
      ['note', paths.note('n'), 'hub://note/n'],
      ['workout', paths.workout('g', 1), 'hub://workout/g/1'],
      ['meals', paths.meals('2026-11-26', 'text'), 'hub://meals/2026-11-26?new=text'],
      ['today', paths.today(), 'hub://today'],
      ['timers', paths.timers(), 'hub://timers'],
      ['pair', paths.pair(), 'hub://pair'],
      ['portrait', paths.portrait(), 'hub://portrait'],
      ['dreams', paths.dreams(), 'hub://dreams'],
      ['chat', paths.chat(), 'hub://chat'],
      ['fill', paths.fill(), 'hub://fill'],
      ['places', paths.places(), 'hub://places'],
      ['mails', paths.mails(), 'hub://mails'],
      ['watches', paths.watches(), 'hub://watches'],
      ['watch', paths.watch('w_13a8c044'), 'hub://watch/w_13a8c044'],
      ['repos', paths.repos('github-github.com', 'widgets'), 'hub://repos/github-github.com?q=widgets'],
      ['activity', paths.activity(), 'hub://activity'],
      ['project', paths.project('p0123456789ab'), 'hub://project/p0123456789ab'],
    ];
    for (const [, built, link] of cases) expect(built).toBe(webPathOf(link));
    expect(cases.map(([kind]) => kind).sort()).toEqual(Object.keys(DEEP_LINKS).sort());
  });

  it('gives every list page a screen', () => {
    for (const path of [
      paths.pullRequests(),
      paths.reviews(),
      paths.pipelines(),
      paths.issues(),
      paths.reminders('pro').split('?')[0]!,
      paths.handoffs(),
      paths.sessions(),
      paths.sport(),
      paths.recipes(),
      paths.guides(),
      paths.tasks(),
      paths.knowledge(),
      paths.search(),
      paths.assistantCard(),
      paths.settings(),
      paths.followUps(),
      paths.sentinel(),
      paths.approvals(),
      paths.mailSend(),
      paths.portraitFacts(),
      paths.portraitGuesses(),
    ]) {
      expect(routeOf(path)?.path, path).not.toBe('*');
    }
  });
});
