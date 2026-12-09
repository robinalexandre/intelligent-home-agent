/**
 * The workout logic of the native HubCore (`Timeline`, `Estimate`, `Plan+Display`, `LogDraft`,
 * `LogForm`, `Effort`, `Feeling`), ported as pure functions: the runner, the Bilan, the log
 * form and the history read only this.
 */

import type {
  Circuit,
  Effort,
  Exercise,
  Log,
  LogCircuit,
  LogIn,
  LogSource,
  WorkoutGuide,
  WorkoutSession,
  WorkoutSlot,
} from '../../api/guides';
import type { LocalDay } from '../../api/types';
import { compareText, locale } from '../../shared/i18n';
import { sportCopy as copy } from './copy';

// --- Durations and amounts -------------------------------------------------------------------

/** "40 s", "1 min 30", "2 min", "1 h 05" (HubCore `Formatters.duration`). */
export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return copy.duration.seconds(s);
  const minutes = Math.floor(s / 60);
  const rest = s % 60;
  if (minutes < 60) return rest > 0 ? copy.duration.minutesSeconds(minutes, rest) : copy.duration.minutes(minutes);
  const hours = Math.floor(minutes / 60);
  return minutes % 60 > 0 ? copy.duration.hoursMinutes(hours, minutes % 60) : copy.duration.hours(hours);
}

const isDigits = (text: string) => /^[0-9]+$/.test(text);

/** "12 répétitions", "10 par bras", "40 s", or both joined. */
export function amount(exercise: Pick<Exercise, 'reps' | 'duration'>): string {
  const parts: string[] = [];
  if (exercise.reps) parts.push(isDigits(exercise.reps) ? copy.amount.reps(Number(exercise.reps)) : exercise.reps);
  if (exercise.duration > 0) parts.push(formatDuration(exercise.duration));
  return parts.join(' · ');
}

export function amountAndLoad(exercise: Exercise): string {
  return [amount(exercise), exercise.load].filter(Boolean).join(' · ');
}

/** What the log starts from: the plan's reps, else the duration ("40 s", a plain space as the web app stored it). */
export function plannedReps(exercise: Exercise): string {
  if (exercise.reps) return exercise.reps;
  return exercise.duration > 0 ? `${exercise.duration} s` : '';
}

/** The centre of the ring on a reps step: "12" over "répétitions", "10" over "par bras", or the text. */
export function repsDisplay(reps: string): { value: string; unit: string; isCount: boolean } {
  const digits = /^[0-9]*/.exec(reps)![0];
  const rest = reps.slice(digits.length).trimStart();
  const isUnit = /^\p{L}/u.test(rest) && !['à', 'a', 'x', 'ou', 'to', 'or'].includes((/^\p{L}+/u.exec(rest)?.[0] ?? '').toLowerCase());
  if (!digits || !(rest === '' || isUnit)) return { value: reps || copy.amount.go, unit: '', isCount: false };
  const unit = rest || (Number(digits) <= 1 ? copy.amount.unitOne : copy.amount.unitMany);
  return { value: digits, unit, isCount: true };
}

/** The first line of an exercise's cue. */
export function cue(exercise: Exercise): string | null {
  return exercise.instructions.split(/\r?\n/).find((line) => line.trim())?.trim() ?? null;
}

// --- The timeline ------------------------------------------------------------------------------

export type StepKind = 'prepare' | 'work' | 'rest' | 'round-rest' | 'circuit-rest';

export interface Step {
  kind: StepKind;
  /** 0 on a reps work step. */
  seconds: number;
  circuit: number;
  round: number;
  exercise: number;
}

export const PREPARE_SECONDS = 10;
export const REPS_SET_SECONDS = 45;

export const isRest = (kind: StepKind) => kind === 'rest' || kind === 'round-rest' || kind === 'circuit-rest';

export function phaseLabel(kind: StepKind): string {
  switch (kind) {
    case 'prepare':
      return copy.phase.prepare;
    case 'work':
      return copy.phase.work;
    case 'rest':
      return copy.phase.rest;
    case 'round-rest':
      return copy.phase.roundRest;
    case 'circuit-rest':
      return copy.phase.circuitRest;
  }
}

/** Every screen of a session in order (HubCore `Timeline`). */
export function timeline(session: WorkoutSession): Step[] {
  const steps: Step[] = [];
  const circuits = session.circuits;
  circuits.forEach((circuit, c) => {
    const exercises = circuit.exercises;
    const rounds = Math.max(1, circuit.rounds);
    for (let round = 1; round <= rounds; round += 1) {
      exercises.forEach((exercise, e) => {
        if (steps.length === 0) steps.push({ kind: 'prepare', seconds: PREPARE_SECONDS, circuit: c, round, exercise: e });
        steps.push({ kind: 'work', seconds: exercise.duration, circuit: c, round, exercise: e });
        let rest = 0;
        let kind: StepKind = 'rest';
        if (e < exercises.length - 1) {
          rest = exercise.rest ?? circuit.rest_between_exercises;
        } else if (round < rounds) {
          rest = circuit.rest_between_rounds;
          kind = 'round-rest';
        } else if (c < circuits.length - 1) {
          rest = circuit.rest_after > 0 ? circuit.rest_after : circuit.rest_between_rounds;
          kind = 'circuit-rest';
        }
        if (rest > 0) steps.push({ kind, seconds: rest, circuit: c, round, exercise: e });
      });
    }
  });
  return steps;
}

/** The next work step after `index`, for "Ensuite". */
export function nextWork(steps: Step[], index: number): number | null {
  if (index >= steps.length - 1) return null;
  for (let i = Math.max(index + 1, 0); i < steps.length; i += 1) if (steps[i]!.kind === 'work') return i;
  return null;
}

/** On a work step that exercise and the next; during a rest the upcoming one ("À suivre"). */
export function focus(steps: Step[], index: number): { shown: number | null; then: number | null; upcoming: boolean } {
  if (steps.length === 0) return { shown: null, then: null, upcoming: false };
  const i = Math.min(Math.max(index, 0), steps.length - 1);
  if (steps[i]!.kind === 'work') return { shown: i, then: nextWork(steps, i), upcoming: false };
  const upcoming = nextWork(steps, i);
  if (upcoming === null) return { shown: null, then: null, upcoming: true };
  return { shown: upcoming, then: nextWork(steps, upcoming), upcoming: true };
}

export function estimatedSeconds(session: WorkoutSession): number {
  return timeline(session).reduce(
    (total, step) => total + (step.seconds > 0 ? step.seconds : step.kind === 'work' ? REPS_SET_SECONDS : 0),
    0,
  );
}

/** "~42 min", never under one minute. */
export function estimateLabel(session: WorkoutSession): string {
  return copy.amount.estimate(Math.max(1, Math.round(estimatedSeconds(session) / 60)));
}

export function exerciseCount(session: WorkoutSession): number {
  return session.circuits.reduce((n, circuit) => n + circuit.exercises.length, 0);
}

export function exerciseAt(session: WorkoutSession, circuit: number, exercise: number): Exercise | null {
  return session.circuits[circuit]?.exercises[exercise] ?? null;
}

export function circuitName(circuit: Pick<Circuit, 'name'>): string {
  return circuit.name || copy.circuit.untitled;
}

/** "repos 20 s entre exercices · 1 min 30 entre tours". */
export function circuitRest(circuit: Circuit): string | null {
  const between = circuit.rest_between_exercises;
  const rounds = circuit.rounds > 1 ? circuit.rest_between_rounds : 0;
  if (between > 0 && rounds > 0) return `${copy.rest.exercises(formatDuration(between))} · ${copy.rest.rounds(formatDuration(rounds))}`;
  if (between > 0) return copy.rest.exercises(formatDuration(between));
  if (rounds > 0) return copy.rest.roundsAlone(formatDuration(rounds));
  return null;
}

/** The session after the latest one done, wrapping; the first without one. */
export function nextSessionIndex(guide: WorkoutGuide, latestSession: string | null | undefined): number {
  if (guide.sessions.length === 0) return 0;
  const index = latestSession ? guide.sessions.findIndex((s) => s.name === latestSession) : -1;
  return index < 0 ? 0 : (index + 1) % guide.sessions.length;
}

// --- Efforts and feelings --------------------------------------------------------------------

export function effortWord(rpe: number): string | null {
  let word: string | null = null;
  for (const from of [1, 3, 5, 7, 9, 10]) if (rpe >= from) word = copy.effort.words[from]!;
  return word;
}

/** Degrees, 140 (green) at 1 to 0 (red) at 10. */
export function effortHue(rpe: number): number {
  const n = Math.min(10, Math.max(1, rpe));
  return Math.floor(140 - ((n - 1) * 140) / 9 + 0.5);
}

/** 1 to 9 rate 1 to 9; 0 rates 10. */
export function rpeForDigit(digit: string): number | null {
  if (!/^[0-9]$/.test(digit)) return null;
  return digit === '0' ? 10 : Number(digit);
}

/** `round` rated anew, or dropped when both rating and note are empty; sorted by round. */
export function settingEffort(list: Effort[], round: number, rpe: number | null, note: string | null): Effort[] {
  const next = list.filter((effort) => effort.round !== round);
  const text = (note ?? '').trim();
  const rating = rpe === 0 ? null : rpe;
  if (rating !== null || text) next.push({ round, rpe: rating, note: text });
  return next.sort((a, b) => a.round - b.round);
}

export const effortOf = (list: Effort[], round: number) => list.find((effort) => effort.round === round) ?? null;

/** The note with a quick note added at the end, or every copy of it taken out. */
export function toggleQuickNote(note: string, quick: string): string {
  const parts = note
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean);
  const same = (part: string) => compareText(part, quick, { sensitivity: 'accent' }) === 0;
  const next = parts.some(same) ? parts.filter((part) => !same(part)) : [...parts, quick];
  return next.join(', ');
}

export function hasQuickNote(note: string, quick: string): boolean {
  return note.split(',').some((part) => compareText(part.trim(), quick, { sensitivity: 'accent' }) === 0);
}

export function feelingLabel(feeling: number | null | undefined): string | null {
  return feeling && feeling >= 1 && feeling <= 5 ? copy.feeling.levels[feeling - 1]! : null;
}

// --- Drafts ------------------------------------------------------------------------------------

export type Efforts = Record<string, Effort[]>;
export const refKey = (circuit: number, exercise: number) => `${circuit}:${exercise}`;

/** The rounds counted per circuit: a round counts once its last exercise was done. */
export function roundsDone(session: WorkoutSession, steps: Step[], done: ReadonlySet<number>): number[] {
  return session.circuits.map((circuit, c) => {
    const last = circuit.exercises.length - 1;
    return steps.reduce(
      (rounds, step, i) => (step.kind === 'work' && step.circuit === c && step.exercise === last && done.has(i) ? Math.max(rounds, step.round) : rounds),
      0,
    );
  });
}

/** The end-of-session form: the plan, the rounds as done and the efforts given during the run. */
export function draftFromRun(session: WorkoutSession, steps: Step[], done: ReadonlySet<number>, efforts: Efforts = {}): LogCircuit[] {
  const rounds = roundsDone(session, steps, done);
  return session.circuits.map((circuit, c) => ({
    name: circuit.name,
    rounds_planned: Math.max(1, circuit.rounds),
    rounds_done: rounds[c] ?? 0,
    exercises: circuit.exercises.map((exercise, e) => ({
      name: exercise.name,
      reps: plannedReps(exercise),
      load: exercise.load,
      done: true,
      efforts: efforts[refKey(c, e)] ?? [],
    })),
  }));
}

/** A session added afterwards: every round done, the plan's reps and loads. */
export function plannedCircuits(session: WorkoutSession): LogCircuit[] {
  return draftFromRun(session, [], new Set()).map((circuit) => ({ ...circuit, rounds_done: circuit.rounds_planned }));
}

/** Efforts of rounds no longer done dropped. */
export function finalized(circuits: LogCircuit[]): LogCircuit[] {
  return circuits.map((circuit) => ({
    ...circuit,
    exercises: circuit.exercises.map((exercise) => ({
      ...exercise,
      efforts: exercise.efforts.filter((effort) => effort.round <= (circuit.rounds_done ?? 0)),
    })),
  }));
}

export function isCompleted(circuits: LogCircuit[]): boolean {
  return circuits.every((circuit) => (circuit.rounds_done ?? 0) >= circuit.rounds_planned);
}

/** The pills: a tap on pill k sets k rounds done, a tap on the last done pill takes it back. */
export function tapRound(done: number, round: number, planned: number): number {
  if (round < 1 || round > planned) return done;
  return Math.min(Math.max(done === round ? round - 1 : round, 0), planned);
}

// --- Days, times and the body sent -------------------------------------------------------------

const pad = (n: number) => String(n).padStart(2, '0');

export function localDay(date: Date): LocalDay {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function localTime(date: Date): string {
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function dayDate(day: LocalDay): Date {
  const [y, m, d] = day.split('-').map(Number);
  return new Date(y!, m! - 1, d!);
}

export function addDays(day: LocalDay, days: number): LocalDay {
  const date = dayDate(day);
  date.setDate(date.getDate() + days);
  return localDay(date);
}

/** The Monday of a day's week. */
export function weekStart(day: LocalDay): LocalDay {
  const date = dayDate(day);
  const offset = (date.getDay() + 6) % 7;
  return addDays(day, -offset);
}

/** An instant in the §1 form: UTC, whole seconds. */
export function instant(date: Date): string {
  return `${date.toISOString().slice(0, 19)}Z`;
}

export function timeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Paris';
  } catch {
    return 'Europe/Paris';
  }
}

export interface LogFormValue {
  session: string;
  circuits: LogCircuit[];
  day: LocalDay;
  /** `HH:MM`. */
  time: string;
  minutes: number | null;
  feeling: number | null;
  notes: string;
}

/** The body of `POST /guides/{id}/logs` or `PUT /logs/{id}` for the log form. */
export function logInFromForm(form: LogFormValue, source: LogSource): LogIn {
  const circuits = finalized(form.circuits);
  const [h, m] = form.time.split(':').map(Number);
  const start = dayDate(form.day);
  start.setHours(h ?? 0, m ?? 0, 0, 0);
  const seconds = form.minutes === null ? null : Math.min(Math.max(form.minutes, 1), 600) * 60;
  return {
    source,
    session: form.session,
    started_at: instant(start),
    finished_at: seconds === null ? null : instant(new Date(start.getTime() + seconds * 1000)),
    duration_seconds: seconds,
    completed: isCompleted(circuits),
    feeling: form.feeling,
    notes: form.notes.slice(0, 2000),
    circuits,
    tz: timeZone(),
    local_day: form.day,
    local_time: form.time,
  };
}

/** How long a log lasted: its duration, else the span from start to finish. */
export function logSeconds(log: Log): number | null {
  if (log.duration_seconds && log.duration_seconds > 0) return Math.round(log.duration_seconds);
  if (log.started_at && log.finished_at) {
    const span = (Date.parse(log.finished_at) - Date.parse(log.started_at)) / 1000;
    if (span > 0) return Math.round(span);
  }
  return null;
}

/** Newest first: by start, else by its day and time. */
export function logSortKey(log: Log): number {
  if (log.started_at) return Date.parse(log.started_at);
  const date = dayDate(log.day);
  const [h, m] = (log.local_time ?? log.time ?? '00:00').split(':').map(Number);
  date.setHours(h ?? 0, m ?? 0);
  return date.getTime();
}

export function sortLogs(logs: Log[]): Log[] {
  return [...logs].sort((a, b) => logSortKey(b) - logSortKey(a));
}

/** "Mardi" for 2: weekdays from 1 (Monday) to 7 (Sunday), as the planned sessions count them. */
export function weekdayName(weekday: number): string {
  // 1 January 2024 was a Monday.
  const text = new Intl.DateTimeFormat(locale(), { weekday: 'long' }).format(new Date(2024, 0, weekday));
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The planned sessions in the week's order, one per day and time. */
export function sortedSlots(slots: WorkoutSlot[]): WorkoutSlot[] {
  const seen = new Set<string>();
  return [...slots]
    .sort((a, b) => a.weekday - b.weekday || a.time.localeCompare(b.time))
    .filter((slot) => {
      const key = `${slot.weekday} ${slot.time}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

/** "mar. 24", or "lun. 23 nov." with the month. */
export function shortDay(day: LocalDay, withMonth = false): string {
  return new Intl.DateTimeFormat(locale(), {
    weekday: 'short',
    day: 'numeric',
    ...(withMonth ? { month: 'short' } : {}),
  }).format(dayDate(day));
}

/** "17 nov.". */
export function dayAndMonth(day: LocalDay, today?: LocalDay): string {
  const sameYear = !today || today.slice(0, 4) === day.slice(0, 4);
  return new Intl.DateTimeFormat(locale(), { day: 'numeric', month: 'short', ...(sameYear ? {} : { year: 'numeric' }) }).format(dayDate(day));
}

/** "Aujourd’hui", "Hier", "Mardi 24 novembre". */
export function dayTitle(day: LocalDay, today: LocalDay): string {
  if (day === today) return copy.history.today;
  if (day === addDays(today, -1)) return copy.history.yesterday;
  const text = new Intl.DateTimeFormat(locale(), {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    ...(day.slice(0, 4) === today.slice(0, 4) ? {} : { year: 'numeric' }),
  }).format(dayDate(day));
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** "Cette semaine", "Semaine dernière", "Semaine du 17 nov.". */
export function weekTitle(start: LocalDay, today: LocalDay): string {
  const current = weekStart(today);
  if (start === current) return copy.history.thisWeek;
  if (start === addDays(current, -7)) return copy.history.lastWeek;
  return copy.history.weekOf(dayAndMonth(start, today));
}

/** "mar. 24 · 18 h 30 · Séance A". */
export function logHeadline(log: Log): string {
  const parts = [shortDay(log.day)];
  const time = log.local_time ?? log.time;
  const match = time ? /^(\d{1,2}):(\d{2})/.exec(time) : null;
  if (match) parts.push(copy.time(Number(match[1]), Number(match[2])));
  if (log.session) parts.push(log.session);
  return parts.join(' · ');
}

/** The minutes field of a stored log; null for none. */
export function logMinutes(seconds: number | null): number | null {
  if (!seconds || seconds <= 0) return null;
  const minutes = Math.floor(seconds / 60 + 0.5);
  return minutes > 0 ? minutes : null;
}
