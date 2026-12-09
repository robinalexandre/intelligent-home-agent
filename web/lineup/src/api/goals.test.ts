import { afterEach, describe, expect, it, vi } from 'vitest';
import { HubClient } from './client';
import { createGoal, deleteGoal, getActivity, listGoals, updateGoal } from './goals';
import { fixtures } from '../test/fixtures';

function clientWith(answer: { status?: number; body?: unknown }) {
  const calls: { method: string; url: string; body: unknown; headers: Headers }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string | URL | Request, init: RequestInit = {}) => {
      calls.push({
        method: init.method ?? 'GET',
        url: String(input),
        body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined,
        headers: new Headers(init.headers),
      });
      return new Response(answer.body === undefined ? null : JSON.stringify(answer.body), {
        status: answer.status ?? 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }),
  );
  return { client: new HubClient({ getToken: () => 'token' }), calls };
}

afterEach(() => vi.unstubAllGlobals());

describe('goals api', () => {
  it('reads the goals and the activity', async () => {
    const { client, calls } = clientWith({ body: fixtures.activity });
    const goals = await listGoals(client);
    expect(goals.data.goals).toHaveLength(4);
    const activity = await getActivity(client);
    expect(activity.data.week.days).toHaveLength(7);
    expect(calls.map((call) => `${call.method} ${new URL(call.url, 'http://x').pathname}`)).toEqual([
      'GET /hub/v1/goals',
      'GET /hub/v1/activity',
    ]);
  });

  it('creates with an idempotency key, updates and deletes', async () => {
    const goal = fixtures.activity.goals[0];
    const { client, calls } = clientWith({ status: 201, body: { goal } });
    await createGoal(client, { metric: 'sessions', period: 'week', target: 3 }, 'key-1');
    expect(calls[0]).toMatchObject({ method: 'POST', body: { metric: 'sessions', period: 'week', target: 3 } });
    expect(calls[0]!.headers.get('Idempotency-Key')).toBe('key-1');

    await updateGoal(client, goal!.id, { target: 4, label: '' });
    expect(calls[1]).toMatchObject({ method: 'PUT', body: { target: 4, label: '' } });
    expect(calls[1]!.url).toContain(`/goals/${goal!.id}`);

    await deleteGoal(client, goal!.id);
    expect(calls[2]).toMatchObject({ method: 'DELETE' });
  });

  it('carries the field of a 422', async () => {
    const { client } = clientWith({ status: 422, body: { detail: 'target must be at least 1.', code: 'invalid', field: 'target' } });
    await expect(createGoal(client, { metric: 'sessions', period: 'week', target: 0 })).rejects.toMatchObject({
      code: 'invalid',
      field: 'target',
    });
  });
});
