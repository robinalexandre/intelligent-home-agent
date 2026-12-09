/** Long-term goals and the week at a glance (docs/hub-api.md §30, `hub_goals.py`). */

import { queryOptions } from '@tanstack/react-query';
import { newIdempotencyKey, type HubClient, type HubResponse } from './client';
import type { Instant, LocalDay } from './types';

export const GOAL_PERIODS = ['week', 'month', 'year'] as const;
export type GoalPeriod = (typeof GOAL_PERIODS)[number];

export const GOAL_METRICS = ['sessions', 'steps', 'active_minutes', 'meal_days', 'weight_kg', 'fat_percent'] as const;
export type GoalMetric = (typeof GOAL_METRICS)[number];

/** An unknown status from a newer hub is read as `unknown`. */
export type GoalStatus = 'done' | 'on_track' | 'behind' | 'unknown';

export interface GoalProgress {
  value: number | null;
  target: number;
  unit: string;
  fraction: number | null;
  status: GoalStatus;
  period: { first: LocalDay; last: LocalDay } | null;
  elapsed: number | null;
  mention: boolean;
}

export interface Goal {
  id: string;
  metric: string;
  period: GoalPeriod | null;
  target: number;
  label: string | null;
  start: number | null;
  created_at: Instant;
  progress: GoalProgress;
}

export interface MetricInfo {
  unit: string;
  /** A target to reach, with no period. */
  body: boolean;
  /** Whether a source can measure it now: only these are offered. */
  available: boolean;
}

export interface GoalsResponse {
  goals: Goal[];
  metrics: Record<string, MetricInfo>;
  periods: string[];
}

export interface ActivityDay {
  date: LocalDay;
  future: boolean;
  sessions: number | null;
  minutes: number | null;
  steps: number | null;
  active_minutes: number | null;
}

export interface ActivityWeek {
  first: LocalDay;
  last: LocalDay;
  today: LocalDay;
  sessions: number | null;
  days: ActivityDay[];
}

export interface ActivityResponse extends GoalsResponse {
  week: ActivityWeek;
}

/** `period` is left out for a body metric. */
export interface GoalForm {
  metric: string;
  period?: GoalPeriod;
  target: number;
  label?: string;
}

export interface GoalChange {
  target?: number;
  period?: GoalPeriod;
  label?: string;
}

const goalPath = (id: string) => `/goals/${encodeURIComponent(id)}`;

export function listGoals(client: HubClient): Promise<HubResponse<GoalsResponse>> {
  return client.send<GoalsResponse>('/goals');
}

export function getActivity(client: HubClient): Promise<HubResponse<ActivityResponse>> {
  return client.send<ActivityResponse>('/activity');
}

export function activityQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['activity'] as const,
    queryFn: () => getActivity(client),
    staleTime: 30_000,
  });
}

export function createGoal(client: HubClient, form: GoalForm, key = newIdempotencyKey()) {
  return client.request<{ goal: Goal }>('/goals', { method: 'POST', body: form, idempotencyKey: key });
}

export function updateGoal(client: HubClient, id: string, change: GoalChange) {
  return client.request<{ goal: Goal }>(goalPath(id), { method: 'PUT', body: change });
}

export function deleteGoal(client: HubClient, id: string) {
  return client.request<void>(goalPath(id), { method: 'DELETE' });
}
