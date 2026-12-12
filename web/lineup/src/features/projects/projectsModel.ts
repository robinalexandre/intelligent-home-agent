/** What Projects shows of the hub's answers: which space a project belongs to, and a step's day in words. */

import { isPlan, type Plan, type Project, type ProjectStep, type StepState } from '../../api/projects';
import type { Space } from '../../api/types';
import { longDay, parseMoment, timeOfDay } from '../../shared/format';
import { projectsCopy as copy } from './copy';

/** A plan marked for a space shows there only, one marked for neither shows in both; the goals are Perso. */
export function inSpace(project: Project, space: Space): boolean {
  if (!isPlan(project)) return space === 'perso';
  return project.space === null || project.space === space;
}

/** "24 décembre", with the hour when the step has one. */
export function stepDay(step: Pick<ProjectStep, 'on'>): string {
  const moment = parseMoment(step.on);
  if (!moment) return step.on;
  const day = longDay(step.on.slice(0, 10));
  return moment.hasTime ? `${day} · ${timeOfDay(moment.hour, moment.minute)}` : day;
}

export function stateOf(state: string): StepState {
  return state === 'validated' || state === 'done' ? state : 'draft';
}

export function planSummary(plan: Plan): string {
  const { drafts, validated, done } = plan.progress;
  return copy.summary(drafts, validated, done);
}

export const SPACE_CHOICES = ['', 'perso', 'pro'] as const;
