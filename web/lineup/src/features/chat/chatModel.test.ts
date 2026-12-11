import { describe, expect, it } from 'vitest';
import { sseParser, type ChatEvent } from '../../api/chat';
import { cardRead, clockOf, defaultSelection, entries, filesProblem, merge, unreadAfter } from './chatModel';
import { item, message } from './testing';
import { pickFormat, problemOf } from './voice';

describe('the thread', () => {
  it('merges by id in the server order, a changed message replacing the old one', () => {
    const merged = merge([message(1), message(3)], [message(2), message(3, { text: 'changed' })]);
    expect(merged.map((m) => m.seq)).toEqual([1, 2, 3]);
    expect(merged[2]!.text).toBe('changed');
  });

  it('folds a turn’s progress lines once it answered, and keeps them live while it runs', () => {
    const user = message(1, { role: 'user' });
    const steps = [message(2, { kind: 'progress', turn: 't_1' }), message(3, { kind: 'progress', turn: 't_1' })];
    const live = entries([user, ...steps], 't_1');
    expect(live.map((e) => e.kind)).toEqual(['message', 'steps']);
    expect(live[1]).toMatchObject({ kind: 'steps', live: true });
    const done = entries([user, ...steps, message(4, { turn: 't_1' })], null);
    expect(done[1]).toMatchObject({ kind: 'steps', live: false });
    expect((done[1] as { steps: unknown[] }).steps).toHaveLength(2);
    expect(done[2]).toMatchObject({ kind: 'message', first: true });
  });
});

describe('the card', () => {
  it('ticks every pending action, none after a hostile read', () => {
    expect([...defaultSelection([item(1, 'others'), item(2, 'none'), item(3, 'none', 'done')])]).toEqual([1, 2]);
    expect(cardRead([item(1, 'others'), item(2, 'hostile')])).toBe('hostile');
    expect([...defaultSelection([item(1, 'others'), item(2, 'hostile')])]).toEqual([]);
    // What no longer waits does not warn.
    expect(cardRead([item(1, 'hostile', 'done'), item(2, 'none')])).toBe('none');
  });
});

describe('what arrived while the reader was up', () => {
  it('counts the messages after the last one seen, never older history or a reload', () => {
    const thread = [message(1), message(2), message(3)];
    expect(unreadAfter(thread, 1)).toBe(2);
    expect(unreadAfter(thread, 3)).toBe(0);
    expect(unreadAfter(thread, null)).toBe(0);
  });

  it('leaves out progress lines and the user’s own words', () => {
    const steps = Array.from({ length: 10 }, (_, i) => message(3 + i, { kind: 'progress' }));
    expect(unreadAfter([message(1), message(2, { role: 'user' }), ...steps, message(13)], 1)).toBe(1);
  });
});

describe('files and voice', () => {
  it('refuses what the hub would', () => {
    const mb = 1024 * 1024;
    expect(filesProblem([{ name: 'a', size: mb }])).toBeNull();
    expect(filesProblem(Array.from({ length: 5 }, (_, i) => ({ name: `${i}`, size: 1 })))).toMatch(/Quatre/);
    expect(filesProblem([{ name: 'big.pdf', size: 11 * mb }])).toMatch(/big.pdf/);
    expect(filesProblem([{ name: 'a', size: 8 * mb }, { name: 'b', size: 8 * mb }])).toMatch(/15 Mo/);
  });

  it('records in the best format the browser has and says why it cannot', () => {
    expect(pickFormat((type) => type === 'audio/mp4')).toBe('audio/mp4');
    expect(pickFormat(() => true)).toBe('audio/webm;codecs=opus');
    expect(problemOf({ name: 'NotAllowedError' })).toMatch(/micro est refusé/);
    expect(problemOf({ name: 'NotFoundError' })).toMatch(/Aucun micro/);
    expect(clockOf(65.4)).toBe('1:05');
  });
});

describe('the event stream', () => {
  it('cuts events across chunks, skips comments, keeps the ids', () => {
    const events: ChatEvent[] = [];
    const feed = sseParser((event) => events.push(event));
    feed('id: 7\nevent: message\ndata: {"id":"m_7","se');
    feed('q":7}\n\n: keep-alive\n\nevent: state\r\ndata: {"working":true}\r\n\r\n');
    feed('event: unknown\ndata: {}\n\nevent: turn\ndata: not json\n\n');
    expect(events).toEqual([
      { event: 'message', id: 7, data: { id: 'm_7', seq: 7 } },
      { event: 'state', id: null, data: { working: true } },
    ]);
  });
});
