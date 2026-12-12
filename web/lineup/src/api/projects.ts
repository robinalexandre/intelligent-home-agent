/** Projects: long tasks, as plans of dated steps or goals measured (docs/hub-api.md §33, `hub_projects.py`). */

import { queryOptions } from '@tanstack/react-query';
import { newIdempotencyKey, type HubClient, type HubResponse } from './client';
import type { Goal } from './goals';
import type { Instant, Space } from './types';

export const STEP_STATES = ['draft', 'validated', 'done'] as const;
export type StepState = (typeof STEP_STATES)[number];

export interface ProjectStep {
  id: string;
  title: string;
  /** `YYYY-MM-DD` or `YYYY-MM-DD HH:MM`. */
  on: string;
  details: string;
  /** An unknown state from a newer hub is read as a draft. */
  state: StepState;
  /** The id of the reminder written when the step was validated. */
  reminder: string | null;
  /** What the user is shown of the step (title, day, details): sent back with the go. */
  digest?: string;
}

export interface PlanProgress {
  steps: number;
  drafts: number;
  validated: number;
  done: number;
  next: string | null;
}

export interface Plan {
  kind: 'plan';
  id: string;
  title: string;
  notes: string;
  space: Space | null;
  /** What the user is shown of the plan itself (title, notes, space), sent back with the go. */
  digest?: string;
  created_at: Instant;
  updated_at: Instant;
  steps: ProjectStep[];
  progress: PlanProgress;
}

/** A goal seen as a project: the goal's own fields, plus a title. */
export interface MeasuredProject extends Goal {
  kind: 'measured';
  title: string;
}

export type Project = Plan | MeasuredProject;

export interface ProjectsResponse {
  projects: Project[];
  /** Absent from a hub of an older release: `measured` and `plan`. */
  kinds?: string[];
  /** Whether a validated step can become a reminder on this server. */
  reminders?: boolean;
}

/** A step as the form sends it; an `id` keeps a draft step it already knew. */
export interface StepForm {
  id?: string;
  title: string;
  on: string;
  details?: string;
}

export interface PlanForm {
  title: string;
  notes?: string;
  space?: Space | null;
  steps?: StepForm[];
}

const path = (id: string) => `/projects/${encodeURIComponent(id)}`;

export const isPlan = (project: Project): project is Plan => project.kind === 'plan';

export function listProjects(client: HubClient): Promise<HubResponse<ProjectsResponse>> {
  return client.send<ProjectsResponse>('/projects');
}

export function projectsQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['projects'] as const,
    queryFn: () => listProjects(client),
    staleTime: 30_000,
  });
}

export function createPlan(client: HubClient, form: PlanForm, key = newIdempotencyKey()) {
  return client.request<{ project: Plan }>('/projects', {
    method: 'POST',
    body: { kind: 'plan', ...form },
    idempotencyKey: key,
  });
}

export function updatePlan(client: HubClient, id: string, change: Partial<PlanForm>) {
  return client.request<{ project: Plan }>(path(id), { method: 'PUT', body: change });
}

export function deleteProject(client: HubClient, id: string) {
  return client.request<void>(path(id), { method: 'DELETE' });
}

/**
 * The draft steps named become reminders. `digests` maps each step to the digest the screen
 * displayed: a step changed since is refused (`409`) and nothing is made.
 */
export function validateSteps(
  client: HubClient,
  id: string,
  steps: Pick<ProjectStep, 'id' | 'digest'>[],
  planDigest?: string,
  key = newIdempotencyKey(),
) {
  const digests = Object.fromEntries(steps.flatMap((step) => (step.digest ? [[step.id, step.digest]] : [])));
  return client.request<{ project: Plan }>(`${path(id)}/validate`, {
    method: 'POST',
    body: { step_ids: steps.map((step) => step.id), digests, ...(planDigest ? { plan_digest: planDigest } : {}) },
    idempotencyKey: key,
  });
}

export function finishStep(client: HubClient, id: string, stepId: string, done = true) {
  return client.request<{ project: Plan }>(`${path(id)}/steps/${encodeURIComponent(stepId)}/done`, {
    method: 'POST',
    body: { done },
  });
}
