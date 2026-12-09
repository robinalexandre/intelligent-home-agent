/** What the Activity screen shows of the hub's answers: names, sentences, figures and bar heights. */

import type { ActivityDay, Goal, GoalMetric, GoalPeriod, GoalStatus, MetricInfo } from '../../api/goals';
import { GOAL_PERIODS } from '../../api/goals';
import { locale } from '../../shared/i18n';
import { number } from '../../shared/format';
import { activityCopy as copy } from './copy';

export const BODY_SUFFIX: Record<string, string> = { weight_kg: ' kg', fat_percent: '%' };

const isPeriod = (value: string | null | undefined): value is GoalPeriod => (GOAL_PERIODS as readonly string[]).includes(value ?? '');

/** A figure of a goal: "3", "72.5 kg", "18%". */
export function figure(metric: string, value: number): string {
  return `${number(value, 1)}${BODY_SUFFIX[metric] ?? ''}`;
}

/** The goal in words, from its metric, period and target ("3 sessions a week"). */
export function goalSentence(goal: Pick<Goal, 'metric' | 'period' | 'target'>): string {
  const target = number(goal.target, 1);
  const period: GoalPeriod = isPeriod(goal.period) ? goal.period : 'week';
  switch (goal.metric as GoalMetric) {
    case 'sessions':
      return copy.sentence.sessions(target, copy.period[period] ?? '');
    case 'steps':
      return copy.sentence.steps(target, copy.over[period] ?? '');
    case 'active_minutes':
      return copy.sentence.active_minutes(target, copy.period[period] ?? '');
    case 'meal_days':
      return copy.sentence.meal_days(target, copy.period[period] ?? '');
    case 'weight_kg':
      return copy.sentence.weight_kg(target);
    case 'fat_percent':
      return copy.sentence.fat_percent(target);
    default:
      return `${copy.metric[goal.metric] ?? goal.metric} ${target}`;
  }
}

/** The goal's own label when it has one, else its sentence. */
export function goalName(goal: Pick<Goal, 'metric' | 'period' | 'target' | 'label'>): string {
  return goal.label?.trim() || goalSentence(goal);
}

export function statusOf(status: string): GoalStatus {
  return status === 'done' || status === 'on_track' || status === 'behind' ? status : 'unknown';
}

/** The ring's fill, 0 to 1, or null when nothing was measured (no ring then). */
export function ringFraction(goal: Goal): number | null {
  if (statusOf(goal.progress.status) === 'unknown') return null;
  const fraction = goal.progress.fraction;
  return typeof fraction === 'number' && Number.isFinite(fraction) ? Math.min(1, Math.max(0, fraction)) : null;
}

export function progressText(goal: Goal): string | null {
  const { value, target } = goal.progress;
  if (value === null || value === undefined) return null;
  return copy.goals.progress(figure(goal.metric, value), figure(goal.metric, target));
}

/** The metrics a goal may be set on: those a source can measure now, and the edited goal's own. */
export function offeredMetrics(metrics: Record<string, MetricInfo>, keep?: string): string[] {
  return Object.entries(metrics)
    .filter(([name, info]) => info.available || name === keep)
    .map(([name]) => name);
}

export const isBody = (metrics: Record<string, MetricInfo>, metric: string): boolean => metrics[metric]?.body ?? metric in BODY_SUFFIX;

/** "Mon", "lun." ... for a `YYYY-MM-DD`. */
export function weekday(day: string): string {
  return new Intl.DateTimeFormat(locale(), { weekday: 'short', timeZone: 'UTC' }).format(new Date(`${day}T00:00:00Z`));
}

export type BarKind = 'steps' | 'active_minutes';

export interface Bar {
  date: string;
  label: string;
  value: number | null;
  /** 0 to 1 of the tallest bar of the week; 0 for a figure that is `null`. */
  height: number;
  future: boolean;
}

/** One bar per day for a figure of the week; a `null` figure is an empty bar, never a zero. */
export function barsOf(days: ActivityDay[], kind: BarKind): Bar[] {
  const values = days.map((day) => day[kind]);
  const tallest = Math.max(1, ...values.map((value) => value ?? 0));
  return days.map((day, index) => {
    const value = values[index] ?? null;
    return { date: day.date, label: weekday(day.date), value, height: value === null ? 0 : value / tallest, future: day.future };
  });
}
