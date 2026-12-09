/**
 * Guides, workout logs and the exercise history (docs/hub-api.md §9.1): programmes, recipes
 * and guides, the logged sessions, and the recipe actions (edit, delete, restore).
 */

import { queryOptions } from '@tanstack/react-query';
import { newIdempotencyKey, type HubClient, type HubResponse } from './client';
import type { Instant, LocalDay } from './types';

export type GuideKind = 'workout' | 'recipe' | 'guide';

export interface GuideSummary {
  id: string;
  kind: GuideKind;
  title: string;
  description: string;
  updated_at: Instant | null;
  /** Workouts: the session names. */
  sessions?: string[];
  /** Recipes and guides: the number of steps. */
  steps?: number;
  duration_minutes?: number;
  space: 'perso';
}

export interface Exercise {
  name: string;
  reps: string;
  /** Seconds; 0 is a reps exercise. */
  duration: number;
  load: string;
  instructions: string;
  /** `images/<sha256>.<ext>` or "". */
  image: string;
  rest?: number;
}

export interface Circuit {
  name: string;
  rounds: number;
  rest_between_exercises: number;
  rest_between_rounds: number;
  rest_after: number;
  notes: string;
  exercises: Exercise[];
}

export interface WorkoutSession {
  name: string;
  notes: string;
  circuits: Circuit[];
}

export interface Ingredient {
  name: string;
  /** With its unit: "200 g". */
  quantity: string;
  group: string;
}

export interface Step {
  title: string;
  text: string;
  /** Seconds; 0 for none. */
  timer: number;
  timer_label: string;
  image: string;
}

interface GuideBase {
  id: string;
  title: string;
  description: string;
  created_at: Instant | null;
  updated_at: Instant | null;
  space: 'perso';
  rev?: string;
}

export interface WorkoutGuide extends GuideBase {
  kind: 'workout';
  equipment: string;
  sessions: WorkoutSession[];
}

export interface StepsGuide extends GuideBase {
  kind: 'recipe' | 'guide';
  servings: string;
  duration_minutes: number;
  ingredients: Ingredient[];
  steps: Step[];
}

export type Guide = WorkoutGuide | StepsGuide;

export interface Effort {
  round: number;
  rpe: number | null;
  note: string;
}

export interface LogExercise {
  name: string;
  reps: string;
  load: string;
  done: boolean;
  efforts: Effort[];
}

export interface LogCircuit {
  name: string;
  rounds_done: number | null;
  rounds_planned: number;
  exercises: LogExercise[];
}

export type LogSource = 'timer' | 'later' | 'chat';

/** The body of `POST /guides/{id}/logs` and `PUT /logs/{id}`: always the whole log. */
export interface LogIn {
  source: LogSource;
  session: string;
  started_at: Instant;
  finished_at: Instant | null;
  duration_seconds: number | null;
  completed: boolean;
  feeling: number | null;
  notes: string;
  circuits: LogCircuit[];
  tz?: string;
  local_day?: LocalDay;
  local_time?: string;
}

export interface Log extends Omit<LogIn, 'started_at'> {
  id: string;
  guide_id: string;
  guide_title: string;
  started_at: Instant | null;
  logged_at: Instant | null;
  updated_at?: Instant | null;
  day: LocalDay;
  time: string;
  space: 'perso';
}

export interface LogsResponse {
  from: LocalDay;
  to: LocalDay;
  logs: Log[];
  weeks: { start: LocalDay; sessions: number }[];
  latest: Log | null;
}

export interface ExerciseHistoryEntry {
  log_id: string;
  day: LocalDay;
  session: string;
  reps: string;
  load: string;
  done: boolean;
  efforts: Effort[];
}

export interface ExerciseHistory {
  name: string;
  entries: ExerciseHistoryEntry[];
}

/** A planned session: `weekday` 1 (Monday) to 7 (Sunday), `time` "HH:MM" in the schedule's zone. */
export interface WorkoutSlot {
  weekday: number;
  time: string;
}

/** When Aujourd'hui offers the next session: from 2 h before a planned one to the end of its day. */
export interface WorkoutWindow extends WorkoutSlot {
  day: LocalDay;
  from: Instant;
  until: Instant;
}

export interface WorkoutSchedule {
  slots: WorkoutSlot[];
  tz: string;
  window: WorkoutWindow | null;
}

const enc = encodeURIComponent;
const guidePath = (id: string) => `/guides/${enc(id)}`;
const logPath = (id: string) => `/logs/${enc(id)}`;

export function isWorkout(guide: Guide): guide is WorkoutGuide {
  return guide.kind === 'workout';
}

// --- Guides --------------------------------------------------------------------------------

export function listGuides(client: HubClient): Promise<HubResponse<{ guides: GuideSummary[] }>> {
  return client.send<{ guides: GuideSummary[] }>('/guides');
}

export function guidesQuery(client: HubClient) {
  return queryOptions({ queryKey: ['guides'] as const, queryFn: () => listGuides(client), staleTime: 60_000 });
}

export function getGuide(client: HubClient, id: string) {
  return client.request<{ guide: Guide; logs: Log[] }>(guidePath(id));
}

export function guideQuery(client: HubClient, id: string) {
  return queryOptions({ queryKey: ['guide', id] as const, queryFn: () => getGuide(client, id), staleTime: 60_000 });
}

/** The whole recipe, on top of the `rev` it was opened on: `412 changed_elsewhere` with `current`. */
export function updateGuide(client: HubClient, guide: StepsGuide, rev: string) {
  return client.request<{ guide: StepsGuide }>(guidePath(guide.id), { method: 'PUT', body: guide, ifMatch: rev });
}

/** To the trash for 30 days. */
export function deleteGuide(client: HubClient, id: string, rev?: string) {
  return client.request<void>(guidePath(id), { method: 'DELETE', ...(rev ? { ifMatch: rev } : {}) });
}

export function restoreGuide(client: HubClient, id: string) {
  return client.request<{ guide: Guide }>(`${guidePath(id)}/restore`, { method: 'POST' });
}

// --- Logs ----------------------------------------------------------------------------------

export function createLog(client: HubClient, guideId: string, log: LogIn, key = newIdempotencyKey()) {
  return client.request<{ log: Log }>(`${guidePath(guideId)}/logs`, { method: 'POST', body: log, idempotencyKey: key });
}

/** `to` required; at most 62 days from `from`. */
export function listLogs(client: HubClient, from: LocalDay, to: LocalDay): Promise<HubResponse<LogsResponse>> {
  return client.send<LogsResponse>('/logs', { query: { from, to } });
}

export function logsQuery(client: HubClient, from: LocalDay, to: LocalDay) {
  return queryOptions({
    queryKey: ['logs', from, to] as const,
    queryFn: () => listLogs(client, from, to),
    staleTime: 30_000,
  });
}

export function getLog(client: HubClient, id: string) {
  return client.request<{ log: Log; guide: Guide | null }>(logPath(id));
}

export function logQuery(client: HubClient, id: string) {
  return queryOptions({ queryKey: ['log', id] as const, queryFn: () => getLog(client, id) });
}

export function updateLog(client: HubClient, id: string, log: LogIn) {
  return client.request<{ log: Log }>(logPath(id), { method: 'PUT', body: log });
}

export function deleteLog(client: HubClient, id: string) {
  return client.request<void>(logPath(id), { method: 'DELETE' });
}

export function exerciseHistory(client: HubClient, name: string, guideId?: string, limit = 20) {
  return client.request<ExerciseHistory>('/exercises/history', { query: { name, guide_id: guideId, limit } });
}

// --- Planned sessions ----------------------------------------------------------------------

/** `404 not_found` on a server older than the planned sessions: nothing to show. */
export function getWorkoutSchedule(client: HubClient) {
  return client.request<WorkoutSchedule>('/workouts/schedule');
}

export function workoutScheduleQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['workout-schedule'] as const,
    queryFn: () => getWorkoutSchedule(client),
    staleTime: 60_000,
    retry: false,
  });
}

/** Replaces the planned sessions whole, in the device's zone. */
export function putWorkoutSchedule(client: HubClient, slots: WorkoutSlot[], tz: string) {
  return client.request<WorkoutSchedule>('/workouts/schedule', { method: 'PUT', body: { slots, tz } });
}

export function exerciseHistoryQuery(client: HubClient, name: string, guideId?: string) {
  return queryOptions({
    queryKey: ['exercise-history', name, guideId ?? null] as const,
    queryFn: () => exerciseHistory(client, name, guideId),
    staleTime: 60_000,
  });
}
