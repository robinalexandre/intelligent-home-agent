/**
 * The one card the Perso hero shows (HubCore `PersoHeroChoice`, DESIGN §7.1), first match
 * wins: a run to resume, a timer, a cooking stepper to resume, a meal not noted yet in its
 * window, the next session of the most recent programme around a planned session.
 */

import type { GuideSummary, WorkoutSchedule, WorkoutSession } from '../../api/guides';
import type { LastWorkout } from '../../api/overview';
import { resumableRun, type SavedRun } from '../../shared/persoState';
import { sortedTimers, type KitchenTimer } from '../../shared/timers';
import { durationText } from '../timers/timersModel';

export type HeroMoment = 'breakfast' | 'lunch' | 'dinner';

export interface NextSession {
  guideId: string;
  guideTitle: string;
  session: number;
  sessionName: string;
  /** "~42 min", once the programme is loaded. */
  estimate: string | null;
}

export type HeroChoice =
  | { kind: 'run'; run: SavedRun }
  | { kind: 'timer'; timer: KitchenTimer; others: number }
  | { kind: 'cooking'; guideId: string; title: string; step: number; steps: number }
  | { kind: 'meal'; moment: HeroMoment }
  | { kind: 'next'; next: NextSession };

export interface HeroInputs {
  savedRun: SavedRun | null;
  timers: KitchenTimer[];
  cooking: { guideId: string; title: string; step: number; steps: number } | null;
  /** The moments noted today; null while today's journal is unknown, so it never guesses. */
  mealsLogged: Set<string> | null;
  nextSession: NextSession | null;
  /** The overview's `workout_schedule`: undefined from a server older than the planned sessions. */
  schedule?: WorkoutSchedule | null;
  now: Date;
}

/**
 * Whether the next session is offered now: always from a server older than the planned
 * sessions, else only inside a planned session's window (none planned: never; the session
 * is started from Sport).
 */
export function sessionOffered(schedule: WorkoutSchedule | null | undefined, now: Date): boolean {
  if (schedule === undefined) return true;
  const window = schedule?.window;
  if (!window) return false;
  const at = now.getTime();
  return Date.parse(window.from) <= at && at < Date.parse(window.until);
}

/** The meal windows, start included and end excluded, in minutes since midnight. */
const WINDOWS: [HeroMoment, number, number][] = [
  ['breakfast', 5 * 60, 10 * 60 + 30],
  ['lunch', 10 * 60 + 30, 14 * 60 + 30],
  ['dinner', 18 * 60 + 30, 22 * 60 + 30],
];

/** The meal whose window `date` is in, null between meals. */
export function mealWindow(date: Date): HeroMoment | null {
  const minutes = date.getHours() * 60 + date.getMinutes();
  return WINDOWS.find(([, start, end]) => minutes >= start && minutes < end)?.[0] ?? null;
}

export function chooseHero(inputs: HeroInputs): HeroChoice | null {
  const run = resumableRun(inputs.savedRun, inputs.now.getTime());
  if (run) return { kind: 'run', run };
  const timer = sortedTimers(inputs.timers, inputs.now.getTime())[0];
  if (timer) return { kind: 'timer', timer, others: inputs.timers.length - 1 };
  if (inputs.cooking) return { kind: 'cooking', ...inputs.cooking };
  const moment = mealWindow(inputs.now);
  if (moment && inputs.mealsLogged && !inputs.mealsLogged.has(moment)) return { kind: 'meal', moment };
  if (!inputs.nextSession || !sessionOffered(inputs.schedule, inputs.now)) return null;
  return { kind: 'next', next: inputs.nextSession };
}

/**
 * The session after `last` in a programme's order, back to the first after the last one;
 * the first when nothing was done yet or `last` is no longer in the programme.
 */
export function nextSessionIndex(last: string | null | undefined, sessions: string[]): number | null {
  if (sessions.length === 0) return null;
  if (!last) return 0;
  const index = sessions.indexOf(last);
  return index < 0 ? 0 : (index + 1) % sessions.length;
}

/** The most recent programme: the one of the last session done, else the latest updated. */
export function recentProgramme(guides: GuideSummary[], last: LastWorkout | null): GuideSummary | null {
  const workouts = guides.filter((guide) => guide.kind === 'workout' && (guide.sessions ?? []).length > 0);
  if (last) {
    const match = workouts.find((guide) => guide.title === last.guide_title);
    if (match) return match;
  }
  let latest: GuideSummary | null = null;
  for (const guide of workouts) {
    if (!latest || (guide.updated_at ?? '') > (latest.updated_at ?? '')) latest = guide;
  }
  return latest;
}

export function nextSessionOf(
  programme: GuideSummary | null,
  last: LastWorkout | null,
  sessions: WorkoutSession[] | null,
): NextSession | null {
  const names = programme?.sessions;
  if (!programme || !names) return null;
  const after = last?.guide_title === programme.title ? last.session : null;
  const index = nextSessionIndex(after, names);
  if (index === null) return null;
  const plan = sessions?.[index];
  return {
    guideId: programme.id,
    guideTitle: programme.title,
    session: index,
    sessionName: names[index]!,
    estimate: plan ? estimateLabel(estimatedSeconds(plan)) : null,
  };
}

/** What a set of reps counts for in a session's estimated length. */
export const REPS_SET_SECONDS = 45;
const PREPARE_SECONDS = 10;

/**
 * A session's length from its timeline (HubCore `Timeline`, `estimate` of the web app): the
 * "get ready", each exercise of each round (45 s for a reps set), and the rests between.
 */
export function estimatedSeconds(session: WorkoutSession): number {
  let total = 0;
  let first = true;
  session.circuits.forEach((circuit, c) => {
    const rounds = Math.max(1, circuit.rounds);
    for (let round = 1; round <= rounds; round += 1) {
      circuit.exercises.forEach((exercise, e) => {
        if (first) {
          total += PREPARE_SECONDS;
          first = false;
        }
        total += exercise.duration > 0 ? exercise.duration : REPS_SET_SECONDS;
        if (e < circuit.exercises.length - 1) total += exercise.rest ?? circuit.rest_between_exercises;
        else if (round < rounds) total += circuit.rest_between_rounds;
        else if (c < session.circuits.length - 1) total += circuit.rest_after > 0 ? circuit.rest_after : circuit.rest_between_rounds;
      });
    }
  });
  return total;
}

/** "~42 min", to the nearest minute and never under one. */
export function estimateLabel(seconds: number): string {
  return `~${durationText(Math.max(1, Math.round(seconds / 60)) * 60)}`;
}
