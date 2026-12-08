import { describe, expect, it } from 'vitest';
import { dayTitle, longDay, nightTitle, onDay } from './format';

// Friday 27 November 2026, as HubCore's FormattersTests.
const today = new Date(2026, 10, 27, 15, 0);

describe('days in words, as the native app says them', () => {
  it('ends a sentence with the day', () => {
    expect(onDay('2026-11-27', today)).toBe('aujourd’hui');
    expect(onDay('2026-11-26', today)).toBe('hier');
    expect(onDay('2026-10-02', today)).toBe('le 2 octobre');
    expect(onDay('2025-10-02', today)).toBe('le 2 octobre 2025');
    expect(longDay('2026-12-20', today)).toBe('20 décembre');
  });

  it('titles a day', () => {
    expect(dayTitle('2026-11-27', today)).toBe('Aujourd’hui');
    expect(dayTitle('2026-11-26', today)).toBe('Hier');
    expect(dayTitle('2026-11-24', today)).toBe('Mardi 24 novembre');
  });

  it('names a night by its evening', () => {
    expect(nightTitle('2026-11-26', today)).toBe('Cette nuit');
    expect(nightTitle('2026-11-25', today)).toBe('Nuit de mercredi à jeudi');
    expect(nightTitle('2026-11-21', today)).toBe('Nuit de samedi à dimanche');
    expect(nightTitle('2026-11-20', today)).toBe('Nuit du 20 novembre');
    expect(nightTitle('2025-11-20', today)).toBe('Nuit du 20 novembre 2025');
  });
});
