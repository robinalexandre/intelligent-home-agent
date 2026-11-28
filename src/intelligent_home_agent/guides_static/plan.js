// The guides app's logic without the page: a workout session's timeline, the log of what
// was done, and time formats. Kept apart so node can test it (tests/test_guides.py).

export const PREPARE_SECONDS = 10;
// What a set of reps takes, roughly, for a session's estimated length.
export const REPS_SECONDS = 45;
// The effort felt (RPE) as a key, each from its value up; the page shows the word of the
// user's language for it (effort_<key> in the app's words).
export const EFFORT_WORDS = [
  [1, "very_easy"],
  [3, "easy"],
  [5, "moderate"],
  [7, "hard"],
  [9, "very_hard"],
  [10, "all_out"],
];

export function effortWord(rpe) {
  let word = "";
  for (const [from, text] of EFFORT_WORDS) if (rpe >= from) word = text;
  return word;
}

// The effort's colour, from green (easy) to red (all out).
export function effortHue(rpe) {
  return Math.round(140 - ((Math.min(10, Math.max(1, rpe)) - 1) * 140) / 9);
}

// A session's length in seconds, reps sets counted at REPS_SECONDS.
export function estimate(session) {
  return timeline(session).reduce(
    (total, step) => total + (step.seconds || (step.type === "work" ? REPS_SECONDS : 0)),
    0,
  );
}

// Every screen of a session in order: a short "get ready", then each exercise of each
// round with the rests between them, circuit after circuit.
export function timeline(session) {
  const steps = [];
  const circuits = session.circuits || [];
  circuits.forEach((circuit, c) => {
    const rounds = circuit.rounds || 1;
    const exercises = circuit.exercises || [];
    for (let round = 1; round <= rounds; round++) {
      exercises.forEach((exercise, e) => {
        if (!steps.length) {
          steps.push({ type: "prepare", seconds: PREPARE_SECONDS, circuit: c, round, exercise: e });
        }
        steps.push({
          type: "work",
          seconds: exercise.duration || 0,
          circuit: c,
          round,
          exercise: e,
        });
        const lastOfRound = e === exercises.length - 1;
        const lastRound = round === rounds;
        let rest = 0;
        let kind = "rest";
        if (!lastOfRound) {
          rest = exercise.rest ?? circuit.rest_between_exercises ?? 0;
        } else if (!lastRound) {
          rest = circuit.rest_between_rounds || 0;
          kind = "round-rest";
        } else if (c < circuits.length - 1) {
          rest = circuit.rest_after || circuit.rest_between_rounds || 0;
          kind = "circuit-rest";
        }
        if (rest > 0) {
          steps.push({ type: kind, seconds: rest, circuit: c, round, exercise: e });
        }
      });
    }
  });
  return steps;
}

// The next exercise after a step, for "Then: ...".
export function nextWork(steps, index) {
  for (let i = index + 1; i < steps.length; i++) {
    if (steps[i].type === "work") return steps[i];
  }
  return null;
}

// How many rounds of each circuit were done: a round counts once its last exercise was.
export function roundsDone(session, steps, doneSteps) {
  return (session.circuits || []).map((circuit, c) => {
    const last = (circuit.exercises || []).length - 1;
    let rounds = 0;
    steps.forEach((step, i) => {
      if (step.type === "work" && step.circuit === c && step.exercise === last && doneSteps.has(i)) {
        rounds = Math.max(rounds, step.round);
      }
    });
    return rounds;
  });
}

// The log the end-of-session form starts from: what was planned, rounds as done.
// efforts: the ratings given during the session, by "circuit:exercise", each
// {round, rpe, note}.
export function draftLog(session, steps, doneSteps, efforts = {}) {
  const done = roundsDone(session, steps, doneSteps);
  return {
    session: session.name,
    circuits: (session.circuits || []).map((circuit, c) => ({
      name: circuit.name,
      rounds_planned: circuit.rounds || 1,
      rounds_done: done[c],
      exercises: (circuit.exercises || []).map((e, i) => ({
        name: e.name,
        reps: e.reps || (e.duration ? `${e.duration} s` : ""),
        load: e.load || "",
        done: true,
        efforts: efforts[`${c}:${i}`] || [],
      })),
    })),
  };
}

export function clock(seconds) {
  const s = Math.max(0, Math.ceil(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rest = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${rest}` : `${m}:${rest}`;
}

export function duration(seconds) {
  if (seconds < 60) return `${seconds} s`;
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  if (m < 60) return s ? `${m} min ${s}` : `${m} min`;
  const h = Math.floor(m / 60);
  return m % 60 ? `${h} h ${m % 60}` : `${h} h`;
}

// A running timer's state from its end time, so it holds through a locked screen.
export function remaining(timer, now) {
  if (timer.paused != null) return timer.paused;
  return Math.max(0, (timer.end - now) / 1000);
}

// --- The food journal ----------------------------------------------------------------------

// The moment a meal noted now most likely is; the user changes it in one tap.
export function defaultMoment(hours, minutes = 0) {
  const t = hours * 60 + minutes;
  if (t >= 5 * 60 && t < 10 * 60 + 30) return "breakfast";
  if (t >= 10 * 60 + 30 && t < 14 * 60 + 30) return "lunch";
  if (t >= 18 * 60 + 30 && t < 22 * 60 + 30) return "dinner";
  return "snack";
}

const pad = (n) => String(n).padStart(2, "0");

// The phone's own day and time, not UTC: a meal at 00:30 belongs to the day it is eaten.
export function localDate(d) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function localTime(d) {
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function addDays(day, days) {
  const [y, m, d] = day.split("-").map(Number);
  return localDate(new Date(y, m - 1, d + days));
}

// A gauge against a daily target band: the fill and the band in % of a scale a quarter
// past the band's top, and where the value stands.
export function gauge(value, [low, high]) {
  const scale = high * 1.25;
  const percent = (x) => Math.round((1000 * Math.min(x, scale)) / scale) / 10;
  return {
    fill: percent(value),
    bandFrom: percent(low),
    bandTo: percent(high),
    state: value < low ? "under" : value > high ? "over" : "in",
  };
}

// --- The workout history ---------------------------------------------------------------------

// The Monday of a day's week.
export function weekStart(day) {
  const [y, m, d] = day.split("-").map(Number);
  const weekday = (new Date(y, m - 1, d).getDay() + 6) % 7;
  return addDays(day, -weekday);
}

export function weekDays(start) {
  return Array.from({ length: 7 }, (_, i) => addDays(start, i));
}

// The instant a day and a time of the phone's own zone stand for, as the server keeps it.
export function startedAt(day, time) {
  const [y, m, d] = day.split("-").map(Number);
  const [h, mi] = (time || "00:00").split(":").map(Number);
  return new Date(y, m - 1, d, h, mi).toISOString();
}

// A session added afterwards starts as planned: every round done, reps and loads of the plan.
export function plannedLog(session) {
  const log = draftLog(session, [], new Set());
  for (const circuit of log.circuits) circuit.rounds_done = circuit.rounds_planned;
  return log;
}

// An exercise's efforts with one round's rating set, or dropped when left empty; by round.
export function setEffort(efforts, round, rpe, note) {
  const list = (efforts || []).filter((e) => e.round !== round);
  const text = (note || "").trim();
  if (rpe || text) list.push({ round, rpe: rpe || null, note: text });
  return list.sort((a, b) => a.round - b.round);
}

// The rounds done of a circuit picked by tapping its pills: a tap on the last one done
// takes it back.
export function tapRound(done, round) {
  return done === round ? round - 1 : round;
}

// What a logged session is ready to be saved as: efforts of rounds no longer done dropped,
// complete when every circuit was done whole.
export function finalLog(log) {
  const circuits = log.circuits.map((circuit) => ({
    ...circuit,
    exercises: circuit.exercises.map((e) => ({
      ...e,
      efforts: (e.efforts || []).filter((f) => f.round <= circuit.rounds_done),
    })),
  }));
  return {
    ...log,
    circuits,
    completed: circuits.every((c) => c.rounds_done >= c.rounds_planned),
  };
}
